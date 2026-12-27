"""Official Groq Cloud text-generation client for Module 7 travel storytelling."""

import json
import time
from typing import Any

from groq import APIConnectionError, APIError, APITimeoutError, AsyncGroq, RateLimitError

from app.core.config import Settings
from app.models.story import StoryStyle
from app.utils.metrics import record_groq_call
from app.utils.observability import extract_groq_usage, trace_operation

STYLE_GUIDANCE: dict[StoryStyle, str] = {
    StoryStyle.EMOTIONAL_NOSTALGIC: (
        "Warm, reflective, emotional, and nostalgic tone focused on cherished memories."
    ),
    StoryStyle.ADVENTURE_EXCITING: (
        "Energetic, dynamic, and exciting tone emphasizing movement, discovery, and momentum."
    ),
    StoryStyle.CINEMATIC_DESCRIPTIVE: (
        "Vivid, cinematic, and atmospheric prose grounded strictly in observed visual details."
    ),
    StoryStyle.SIMPLE_PERSONAL_DIARY: (
        "Authentic, straightforward, first-person personal travel diary tone."
    ),
    StoryStyle.PROFESSIONAL_TRAVEL_BLOG: (
        "Polished, engaging, well-structured professional travel blog narrative."
    ),
    StoryStyle.SOCIAL_MEDIA_SHORT: (
        "Concise, punchy, and engaging social-media-ready storytelling."
    ),
}

_GROUNDING_RULES = (
    "STRICT GROUNDING RULES:\n"
    "1. Use ONLY the verified trip details, chronological dates, notes, stored image "
    "analyses, and location facts provided in the JSON context.\n"
    "2. NEVER invent places, landmarks, restaurants, events, activities, people, companions, "
    "weather, or experiences that are not present in the provided context.\n"
    "3. Treat items under `uncertain_or_missing` (such as `ai_suggestion` locations or "
    "missing metadata) with appropriate caution—never present unverified suggestions as "
    "confirmed facts, and never fabricate missing dates or locations.\n"
    "4. Prefer memories marked `is_accepted_highlight: true` as focal moments.\n"
    "5. Follow the requested writing style and any optional user instructions, as long as "
    "they do not ask you to fabricate facts.\n"
    "6. Return ONLY a single valid JSON object matching the requested schema."
)


class StoryConfigurationError(Exception):
    """Raised when Groq API key or story model configuration is missing."""


class StoryRateLimitError(Exception):
    """Raised when Groq API rate-limits the storytelling request."""


class StoryTimeoutError(Exception):
    """Raised when the Groq storytelling API call times out."""


class StoryProviderError(Exception):
    """Raised when Groq API returns an error or invalid structured response."""


def validate_story_configuration(settings: Settings) -> tuple[str, str]:
    """Verify Groq API key and text-generation model without silently switching models."""
    api_key = (settings.groq_api_key or "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        raise StoryConfigurationError("Groq API key is not configured.")

    model = (settings.groq_story_model or "").strip()
    if not model:
        raise StoryConfigurationError("Groq story model is not configured.")

    return api_key, model


def _extract_json_content(raw_content: str) -> dict[str, Any]:
    """Parse JSON returned by the model, stripping optional markdown fences."""
    cleaned = raw_content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("AI response JSON must be an object.")
    return parsed


class GroqStoryClient:
    """Asynchronous client wrapping the official Groq SDK for travel storytelling."""

    async def _complete_json(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        settings: Settings,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        operation_name: str = "groq.story.complete_json",
    ) -> dict[str, Any]:
        api_key, model = validate_story_configuration(settings)
        client = AsyncGroq(
            api_key=api_key,
            timeout=settings.groq_timeout_seconds,
        )
        with trace_operation(
            operation_name,
            as_type="generation",
            model=model,
            model_parameters={"temperature": temperature, "max_completion_tokens": max_tokens},
            input_data={
                "system_prompt": system_prompt,
                "user_payload": user_payload,
            },
            metadata={"provider": "groq", "operation": operation_name},
        ) as obs:
            groq_start = time.perf_counter()
            try:
                completion = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                    ],
                    temperature=temperature,
                    max_completion_tokens=max_tokens,
                    response_format={"type": "json_object"},
                )
            except APITimeoutError as exc:
                record_groq_call(operation_name, model, time.perf_counter() - groq_start, error_type="timeout")
                err = StoryTimeoutError("Groq storytelling API request timed out.")
                obs.record_error(err)
                raise err from exc
            except RateLimitError as exc:
                record_groq_call(operation_name, model, time.perf_counter() - groq_start, error_type="rate_limit")
                err = StoryRateLimitError("Groq API rate limit exceeded. Please retry later.")
                obs.record_error(err)
                raise err from exc
            except (APIConnectionError, APIError) as exc:
                record_groq_call(operation_name, model, time.perf_counter() - groq_start, error_type="provider_error")
                err = StoryProviderError(
                    f"Groq storytelling API request failed ({type(exc).__name__})."
                )
                obs.record_error(err)
                raise err from exc
            finally:
                await client.close()

            groq_duration = time.perf_counter() - groq_start
            choices = getattr(completion, "choices", None) or []
            if not choices or getattr(choices[0], "message", None) is None:
                record_groq_call(operation_name, model, groq_duration, error_type="empty_response")
                err = StoryProviderError("Groq storytelling API returned no completion choices.")
                obs.record_error(err)
                raise err

            raw_content = choices[0].message.content
            if not isinstance(raw_content, str) or not raw_content.strip():
                record_groq_call(operation_name, model, groq_duration, error_type="empty_response")
                err = StoryProviderError("Groq storytelling API returned an empty response.")
                obs.record_error(err)
                raise err

            usage_details = extract_groq_usage(completion)
            try:
                parsed = _extract_json_content(raw_content)
            except (json.JSONDecodeError, ValueError) as exc:
                record_groq_call(
                    operation_name,
                    model,
                    groq_duration,
                    error_type="invalid_json",
                    usage_details=usage_details,
                )
                err = StoryProviderError(
                    "Groq storytelling API returned an invalid JSON response."
                )
                obs.record_error(err)
                raise err from exc

            record_groq_call(
                operation_name,
                model,
                groq_duration,
                usage_details=usage_details,
            )
            obs.update(
                output=parsed,
                usage_details=usage_details,
                metadata={"status": "success"},
            )
            return parsed

    async def generate_story(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        instructions: str | None,
        include_daily_summaries: bool,
        settings: Settings,
    ) -> dict[str, Any]:
        """Generate a complete chronological travel story and optional daily summaries."""
        style_desc = STYLE_GUIDANCE[writing_style]
        system_prompt = (
            "You are a grounded travel storyteller.\n"
            f"Writing style ({writing_style.value}): {style_desc}\n"
            f"{_GROUNDING_RULES}\n"
            "Return JSON with keys:\n"
            "- title (string): compelling title grounded in the trip.\n"
            "- content (string): chronological narrative weaving the trip's memories.\n"
            "- daily_summaries (array of objects): "
            + (
                "one object per day in chronological order with keys "
                "`day_number` (int), `travel_date` (YYYY-MM-DD), `summary` (string, "
                "non-repetitive), `source_memory_ids` (array of strings)."
                if include_daily_summaries
                else "empty array []."
            )
        )
        payload = {
            "writing_style": writing_style.value,
            "instructions": instructions,
            "include_daily_summaries": include_daily_summaries,
            "trip_context": context_payload,
        }
        parsed = await self._complete_json(
            system_prompt,
            payload,
            settings,
            max_tokens=2500,
            operation_name="groq.story.generate",
        )
        title = parsed.get("title")
        content = parsed.get("content")
        if not isinstance(title, str) or not title.strip():
            raise StoryProviderError("Groq storytelling response is missing a valid title.")
        if not isinstance(content, str) or not content.strip():
            raise StoryProviderError("Groq storytelling response is missing valid content.")
        daily = parsed.get("daily_summaries")
        if daily is None:
            daily = []
        if not isinstance(daily, list):
            raise StoryProviderError("Groq storytelling response has invalid daily_summaries.")
        return {
            "title": title.strip(),
            "content": content.strip(),
            "daily_summaries": daily,
        }

    async def generate_daily_summaries(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        instructions: str | None,
        settings: Settings,
        previous_summaries: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Generate chronological, non-repetitive summaries for each travel day."""
        style_desc = STYLE_GUIDANCE[writing_style]
        is_regen = bool(previous_summaries)
        regen_clause = (
            "\nREGENERATION REQUIREMENT:\n"
            "- The user explicitly clicked Regenerate Summary. Write a fresh, improved narrative "
            "using ALL current visual details, meaningful notes, captions, and verified locations. "
            "Do NOT reuse or lightly tweak the phrasing from `previous_summaries`.\n"
            if is_regen
            else ""
        )
        system_prompt = (
            "You are an image-aware travel storyteller writing personalized daily travel diary entries.\n"
            f"Writing style ({writing_style.value}): {style_desc}\n"
            f"{_GROUNDING_RULES}\n"
            "STORYTELLING QUALITY RULES:\n"
            "- Weave together ALL available signals for each day: visual details from "
            "`vision_analysis` (scene_description, caption, natural_elements, buildings_and_landmarks, "
            "objects_detected, activities), the user's `caption` and `note_text`, verified `location`, "
            "and trip destination/date.\n"
            "- Connect moments into a cohesive, natural narrative—never list photos one by one, "
            "never just rewrite the user's note, and never write generic filler like "
            "'We visited some places and enjoyed the day' or 'It was a simple, quiet moment captured on the day'.\n"
            "- Keep each day distinct; never repeat the same phrasing across different days.\n"
            "- Match length naturally to the amount of available detail: write a richer paragraph "
            "when several photographs and notes are provided, and keep it concise and honest when "
            "only one or two memories exist.\n"
            "- If an exact landmark or location cannot be confirmed from verified facts, describe "
            "only the visible scenery and surroundings without guessing.\n"
            "- If a day has insufficient meaningful information (e.g. missing notes/analyses or "
            "items ignored as low quality), write a short factual summary without fabricating details.\n"
            f"{regen_clause}"
            "Return JSON with key `daily_summaries`: array of objects with keys "
            "`day_number` (int), `travel_date` (YYYY-MM-DD), `summary` (string), "
            "`source_memory_ids` (array of strings)."
        )
        payload: dict[str, Any] = {
            "writing_style": writing_style.value,
            "instructions": instructions,
            "trip_context": context_payload,
        }
        if previous_summaries:
            payload["previous_summaries"] = previous_summaries
        parsed = await self._complete_json(
            system_prompt,
            payload,
            settings,
            max_tokens=2000,
            temperature=0.65 if is_regen else 0.4,
            operation_name="groq.story.daily_summaries",
        )
        daily = parsed.get("daily_summaries")
        if not isinstance(daily, list):
            raise StoryProviderError("Groq daily summaries response is invalid.")
        return daily

    async def generate_photo_captions(
        self,
        photo_contexts: list[dict[str, Any]],
        writing_style: StoryStyle,
        instructions: str | None,
        settings: Settings,
    ) -> list[dict[str, Any]]:
        """Generate grounded, personalized captions for selected photos."""
        style_desc = STYLE_GUIDANCE[writing_style]
        system_prompt = (
            "You are a grounded travel photo caption writer.\n"
            f"Writing style ({writing_style.value}): {style_desc}\n"
            f"{_GROUNDING_RULES}\n"
            "Write a concise, personalized caption for each photo using ONLY its stored "
            "analysis, note/title, date, and verified location.\n"
            "Return JSON with key `captions`: array of objects with keys "
            "`memory_id` (string) and `caption` (string)."
        )
        payload = {
            "writing_style": writing_style.value,
            "instructions": instructions,
            "photos": photo_contexts,
        }
        parsed = await self._complete_json(
            system_prompt,
            payload,
            settings,
            max_tokens=1500,
            operation_name="groq.story.photo_captions",
        )
        captions = parsed.get("captions")
        if not isinstance(captions, list):
            raise StoryProviderError("Groq photo captions response is invalid.")
        return captions

    async def generate_creative_kit(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        post_length: str,
        instructions: str | None,
        settings: Settings,
    ) -> dict[str, Any]:
        """Generate grounded social media posts, creative titles, quotes, and closing messages."""
        style_desc = STYLE_GUIDANCE[writing_style]
        system_prompt = (
            "You are a grounded travel copywriter.\n"
            f"Writing style ({writing_style.value}): {style_desc}\n"
            f"Preferred post length: {post_length}.\n"
            f"{_GROUNDING_RULES}\n"
            "Return ONLY a single JSON object with these keys:\n"
            "- creative_titles (array of 4 distinct, evocative trip title strings)\n"
            "- instagram_posts (array of 2 objects with `tone` and `text`)\n"
            "- facebook_posts (array of 2 objects with `tone` and `text`)\n"
            "- short_captions (array of 4 concise social caption strings)\n"
            "- hashtags (array of 8-12 relevant travel hashtag strings starting with #)\n"
            "- quotes (array of 4 objects with `theme` ('emotional_nostalgic' or 'adventure') and `text`)\n"
            "- closing_messages (array of 2 personalized closing message strings)"
        )
        payload = {
            "writing_style": writing_style.value,
            "post_length": post_length,
            "instructions": instructions,
            "trip_context": context_payload,
        }
        parsed = await self._complete_json(
            system_prompt,
            payload,
            settings,
            max_tokens=2200,
            operation_name="groq.story.creative_kit",
        )
        return parsed

    async def generate_photo_social_content(
        self,
        photo_context: dict[str, Any],
        theme: str,
        platform: str,
        settings: Settings,
    ) -> dict[str, Any]:
        """Generate grounded social media content for a single photograph using its vision analysis."""
        theme_guidance = {
            "cinematic": "Atmospheric, vivid, film-like storytelling focused on light, framing, and mood.",
            "minimal": "Clean, crisp, understated modern minimalism with short impactful lines.",
            "adventure": "Energetic, bold, exploration-driven tone highlighting movement and discovery.",
            "emotional": "Warm, heartfelt, nostalgic reflection celebrating meaningful travel moments.",
            "luxury": "Refined, elevated, editorial travel-magazine voice with polished sophistication.",
            "fun_casual": "Playful, friendly, conversational tone that feels natural and upbeat.",
        }.get(theme, "Natural, engaging travel storytelling.")

        platform_guidance = {
            "instagram": "Tailored for Instagram: engaging hook, scannable rhythm, and strong visual storytelling.",
            "facebook": "Tailored for Facebook: warm, shareable narrative great for friends and family.",
            "general": "Versatile social copy that works seamlessly across any social platform.",
        }.get(platform, "Versatile social copy.")

        system_prompt = (
            "You are a grounded AI Social Media Content Creator for travel photography.\n"
            f"Selected theme ({theme}): {theme_guidance}\n"
            f"Target platform ({platform}): {platform_guidance}\n"
            f"{_GROUNDING_RULES}\n"
            "PHOTO-SPECIFIC RULES:\n"
            "- Base every title, caption, hashtag, quote, and description strictly on THIS photograph's "
            "`vision_analysis`, user caption/notes, verified location, date, and trip context.\n"
            "- NEVER invent landmarks, activities, companions, or events not confirmed in the photo context.\n"
            "Return ONLY a single JSON object with keys:\n"
            "- creative_titles (array of 3 distinct creative title strings for this photo)\n"
            "- captions (array of 3 engaging social media caption strings tailored to the theme and platform)\n"
            "- hashtags (array of 8-12 relevant hashtags starting with #)\n"
            "- quotes (array of 3 memorable travel quote strings matching the selected theme)\n"
            "- photo_description (string: accurate, vivid 2-3 sentence description of what is visible in the photo)"
        )
        payload = {
            "theme": theme,
            "platform": platform,
            "photo_context": photo_context,
        }
        return await self._complete_json(
            system_prompt,
            payload,
            settings,
            max_tokens=1600,
            temperature=0.55,
            operation_name="groq.story.photo_social_studio",
        )
