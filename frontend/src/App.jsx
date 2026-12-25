import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Camera,
  Compass,
  Eye,
  EyeOff,
  Lock,
  LogIn,
  Mail,
  MapPin,
  Plane,
  Sparkles,
  Wand2,
} from "lucide-react";
import loginBeachImg from "./assets/login-beach.jpg";
import loginMountainsImg from "./assets/login-mountains.jpg";
import loginSantoriniImg from "./assets/login-santorini.jpg";
import {
  clearAuthSession,
  configureAuthHandlers,
  fetchCurrentUser,
  fetchTrips,
  hasStoredSessionHint,
  LEGACY_TOKEN_KEY,
  loginUser,
  logoutUser,
  refreshAccessToken,
  registerUser,
  setAccessToken,
} from "./api/client.js";
import Header from "./components/Header.jsx";
import Sidebar from "./components/Sidebar.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Highlights from "./pages/Highlights.jsx";
import Journal from "./pages/Journal.jsx";
import MemoryGallery from "./pages/MemoryGallery.jsx";
import SocialMediaQuotes from "./pages/SocialMediaQuotes.jsx";
import Stories from "./pages/Stories.jsx";
import Timeline from "./pages/Timeline.jsx";
import TravelPresentation from "./pages/TravelPresentation.jsx";
import Trips from "./pages/Trips.jsx";
import UploadMemories from "./pages/UploadMemories.jsx";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem(LEGACY_TOKEN_KEY) || "");
  const [sessionBootstrapping, setSessionBootstrapping] = useState(
    () => !localStorage.getItem(LEGACY_TOKEN_KEY) && hasStoredSessionHint()
  );
  const [user, setUser] = useState(null);
  const [authMode, setAuthMode] = useState("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState(() => {
    try {
      return localStorage.getItem("triptales_remembered_email") || "";
    } catch {
      return "";
    }
  });
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(() => {
    try {
      return Boolean(localStorage.getItem("triptales_remembered_email"));
    } catch {
      return false;
    }
  });
  const [authNotice, setAuthNotice] = useState("");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [trips, setTrips] = useState([]);
  const [selectedTripId, setSelectedTripId] = useState("");
  const [activePage, setActivePage] = useState("dashboard");
  const [mobileOpen, setMobileOpen] = useState(false);

  const clearLocalAuthState = useCallback((reason = "") => {
    clearAuthSession();
    setToken("");
    setUser(null);
    setTrips([]);
    setSelectedTripId("");
    setActivePage("dashboard");
    setSessionBootstrapping(false);
    if (reason) {
      setAuthError(reason);
    }
  }, []);

  const handleLogout = useCallback(
    async (reason = "") => {
      await logoutUser();
      clearLocalAuthState(reason);
    },
    [clearLocalAuthState]
  );

  // Wire centralized automatic token refresh & single-fire expiry redirect.
  useEffect(() => {
    configureAuthHandlers({
      onTokenRefreshed: (newToken, refreshedUser) => {
        setToken(newToken);
        if (refreshedUser) {
          setUser(refreshedUser);
        }
      },
      onSessionExpired: (message) => {
        clearLocalAuthState(message || "Your session has expired. Please sign in again.");
      },
    });
    return () => {
      configureAuthHandlers({});
    };
  }, [clearLocalAuthState]);

  // Restore session silently on browser refresh using the HttpOnly refresh cookie.
  useEffect(() => {
    if (token) {
      setAccessToken(token);
      setSessionBootstrapping(false);
      return;
    }
    if (!hasStoredSessionHint()) {
      setSessionBootstrapping(false);
      return;
    }
    let active = true;
    refreshAccessToken()
      .then((data) => {
        if (!active) return;
        setToken(data.access_token);
        if (data.user) {
          setUser(data.user);
        }
      })
      .catch((err) => {
        if (!active) return;
        if (err?.status === 401 || err?.status === 403) {
          clearLocalAuthState("Your session has expired. Please sign in again.");
        }
      })
      .finally(() => {
        if (active) {
          setSessionBootstrapping(false);
        }
      });
    return () => {
      active = false;
    };
  }, [token, clearLocalAuthState]);

  const loadWorkspace = useCallback(
    async (preferredTripId = "") => {
      if (!token) return;
      try {
        const [me, list] = await Promise.all([fetchCurrentUser(token), fetchTrips(token)]);
        setUser(me);
        setTrips(list);
        setSelectedTripId((prev) => {
          if (preferredTripId && list.some((t) => t.id === preferredTripId)) {
            return preferredTripId;
          }
          if (prev && list.some((t) => t.id === prev)) {
            return prev;
          }
          return list.length > 0 ? list[0].id : "";
        });
      } catch (err) {
        if (err.status === 401) {
          clearLocalAuthState("Your session has expired. Please sign in again.");
        } else {
          setTrips([]);
        }
      }
    },
    [token, clearLocalAuthState]
  );

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  async function handleAuthSubmit(e) {
    e.preventDefault();
    setAuthError("");
    setAuthNotice("");
    setAuthLoading(true);
    try {
      if (authMode === "register") {
        await registerUser(fullName, email, password);
      }
      const res = await loginUser(email, password);
      try {
        if (rememberMe && email.trim()) {
          localStorage.setItem("triptales_remembered_email", email.trim());
        } else {
          localStorage.removeItem("triptales_remembered_email");
        }
      } catch {
        // Ignore storage errors
      }
      setAccessToken(res.access_token);
      setToken(res.access_token);
      if (res.user) {
        setUser(res.user);
      }
      setPassword("");
    } catch (err) {
      setAuthError(err.message || "Authentication failed.");
    } finally {
      setAuthLoading(false);
    }
  }

  if (sessionBootstrapping) {
    return (
      <div className="min-h-screen bg-[#FFF8EE] flex items-center justify-center p-6">
        <div className="text-center space-y-3">
          <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-[#0D9488] to-[#3B82F6] text-white flex items-center justify-center mx-auto shadow-md animate-pulse">
            <Compass className="h-7 w-7" />
          </div>
          <p className="text-lg font-bold text-[#172554]">Restoring your session...</p>
        </div>
      </div>
    );
  }

  if (!token) {
    return (
      <div className="min-h-screen w-full flex flex-col lg:flex-row overflow-x-hidden bg-[#EEF3FF]">
        {/* Left section (~62%) – Scenic travel branding */}
        <section className="relative lg:w-[62%] min-h-[560px] lg:min-h-screen flex flex-col justify-between px-7 py-8 sm:px-12 sm:py-10 xl:px-14 xl:py-11 text-white overflow-hidden bg-[linear-gradient(125deg,#041B4A_0%,#083B82_38%,#0487C4_72%,#20C6C4_100%)]">
          {/* Atmospheric soft clouds / glow */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-24 left-1/4 h-72 w-72 rounded-full bg-[#38BDF8]/25 blur-3xl"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-[18%] right-[12%] h-24 w-48 rounded-full bg-white/15 blur-2xl"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-[8%] left-[44%] h-16 w-40 rounded-full bg-white/12 blur-2xl"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute bottom-0 inset-x-0 h-60 bg-gradient-to-t from-[#3B3B98]/55 via-[#2563EB]/20 to-transparent"
          />

          {/* Scenic layered mountains & ocean silhouette along bottom */}
          <svg
            aria-hidden="true"
            viewBox="0 0 900 220"
            preserveAspectRatio="none"
            className="pointer-events-none absolute bottom-0 inset-x-0 w-full h-44 sm:h-52 z-0"
          >
            <defs>
              <linearGradient id="mtnFar" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#3B6FB6" stopOpacity="0.45" />
                <stop offset="100%" stopColor="#2D4A9A" stopOpacity="0.65" />
              </linearGradient>
              <linearGradient id="mtnNear" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#1E4B8F" stopOpacity="0.7" />
                <stop offset="100%" stopColor="#1B2A6B" stopOpacity="0.92" />
              </linearGradient>
              <linearGradient id="waterGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#4F46E5" stopOpacity="0.45" />
                <stop offset="50%" stopColor="#38BDF8" stopOpacity="0.4" />
                <stop offset="100%" stopColor="#A78BFA" stopOpacity="0.55" />
              </linearGradient>
            </defs>
            <path
              d="M0,175 L120,120 L210,145 L330,90 L420,130 L540,72 L640,125 L760,82 L900,140 L900,220 L0,220 Z"
              fill="url(#mtnFar)"
            />
            <path
              d="M0,190 L95,152 L195,168 L285,125 L395,158 L505,112 L610,152 L725,118 L830,158 L900,142 L900,220 L0,220 Z"
              fill="url(#mtnNear)"
            />
            <rect x="0" y="180" width="900" height="40" fill="url(#waterGrad)" />
            <path
              d="M0,196 Q220,188 450,198 T900,194 L900,220 L0,220 Z"
              fill="#60A5FA"
              fillOpacity="0.28"
            />
          </svg>

          {/* Curved organic white-lavender wave separating left and right panels on desktop */}
          <svg
            aria-hidden="true"
            viewBox="0 0 120 800"
            preserveAspectRatio="none"
            className="hidden lg:block pointer-events-none absolute top-0 -right-px h-full w-20 xl:w-28 z-10"
          >
            <path
              d="M120,0 L70,0 C30,130 12,265 42,415 C68,545 55,685 110,800 L120,800 Z"
              fill="#EDF2FF"
            />
          </svg>

          {/* Dotted heart-loop flight path & small airplane at top-right */}
          <div
            aria-hidden="true"
            className="hidden sm:block pointer-events-none absolute top-5 right-14 lg:right-24 w-64 h-36 z-10"
          >
            <svg viewBox="0 0 280 140" className="w-full h-full overflow-visible">
              <path
                d="M15,105 C45,95 65,68 58,48 C50,28 28,36 32,56 C36,78 72,96 105,82 C135,70 165,42 215,32"
                fill="none"
                stroke="rgba(255,255,255,0.68)"
                strokeWidth="2.2"
                strokeDasharray="6 6"
                strokeLinecap="round"
              />
            </svg>
            <Plane className="h-9 w-9 text-white/95 absolute top-3 right-6 rotate-[-18deg] drop-shadow-md fill-white/85" />
          </div>

          {/* Top-left branding */}
          <div className="relative z-20 flex items-center gap-3.5">
            <div className="h-12 w-12 sm:h-14 sm:w-14 rounded-2xl bg-gradient-to-br from-[#FBBF24] via-[#FF6B6B] to-[#9333EA] flex items-center justify-center shadow-lg ring-2 ring-white/25 shrink-0">
              <Plane className="h-6 w-6 sm:h-7 sm:w-7 text-white -rotate-12" />
            </div>
            <div>
              <span className="text-2xl sm:text-[30px] font-extrabold tracking-tight block leading-none">
                TripTales AI
              </span>
              <span className="text-xs sm:text-sm font-medium text-white/80 tracking-wide mt-1 block">
                Travel Memory &amp; Story Studio
              </span>
            </div>
          </div>

          {/* Middle content: headline + Polaroid collage */}
          <div className="relative z-20 grid grid-cols-1 xl:grid-cols-12 gap-8 items-center my-10 lg:my-4">
            <div className="xl:col-span-6 space-y-6">
              <div>
                <h2 className="text-[36px] sm:text-[46px] xl:text-[52px] font-extrabold leading-[1.1] tracking-tight">
                  Turn every journey
                  <br />
                  into a{" "}
                  <span className="bg-gradient-to-r from-[#8B5CF6] via-[#818CF8] to-[#22D3EE] bg-clip-text text-transparent">
                    vibrant
                  </span>
                  <br />
                  travel keepsake.
                </h2>
                {/* Curved yellow underline below headline */}
                <svg
                  aria-hidden="true"
                  viewBox="0 0 280 18"
                  className="w-56 sm:w-64 h-4 mt-2"
                >
                  <path
                    d="M4,13 Q95,2 276,8"
                    fill="none"
                    stroke="url(#underlineYellow)"
                    strokeWidth="4.5"
                    strokeLinecap="round"
                  />
                  <defs>
                    <linearGradient id="underlineYellow" x1="0" y1="0" x2="1" y2="0">
                      <stop offset="0%" stopColor="#FBBF24" />
                      <stop offset="65%" stopColor="#FDE047" stopOpacity="0.85" />
                      <stop offset="100%" stopColor="#FBBF24" stopOpacity="0.1" />
                    </linearGradient>
                  </defs>
                </svg>
              </div>

              <p className="text-base sm:text-[17px] font-medium text-white/90 leading-relaxed max-w-md">
                Organize real travel photographs and videos day by day, map verified GPS moments,
                discover smart highlights, and craft illustrated stories and printable journals.
              </p>

              {/* Four horizontal circular feature icons */}
              <div className="grid grid-cols-4 gap-3 sm:gap-5 max-w-md pt-2">
                {[
                  { icon: Camera, label: "Capture\nMemories" },
                  { icon: Wand2, label: "AI Stories\n& Captions" },
                  { icon: BookOpen, label: "Digital\nJournals" },
                  { icon: MapPin, label: "Smart\nTimeline" },
                ].map(({ icon: Icon, label }) => (
                  <div key={label} className="flex flex-col items-center text-center gap-2">
                    <div className="h-12 w-12 sm:h-14 sm:w-14 rounded-full bg-white/20 border border-white/25 backdrop-blur-sm flex items-center justify-center shadow-md">
                      <Icon className="h-5 w-5 sm:h-6 sm:w-6 text-white" />
                    </div>
                    <span className="text-[11px] sm:text-xs font-semibold text-white/90 whitespace-pre-line leading-tight">
                      {label}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Three overlapping rotated Polaroid travel photographs */}
            <div className="hidden sm:flex xl:col-span-6 relative h-[320px] xl:h-[370px] items-center justify-center lg:pr-10">
              {/* Small sparkle lines above Santorini */}
              <svg
                aria-hidden="true"
                viewBox="0 0 40 40"
                className="absolute top-5 left-2 xl:left-4 h-9 w-9 text-white/85 z-30"
              >
                <line x1="12" y1="28" x2="4" y2="16" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
                <line x1="20" y1="22" x2="18" y2="6" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
                <line x1="28" y1="24" x2="34" y2="12" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
              </svg>

              {/* Polaroid 1: Santorini (main left) */}
              <div className="relative z-20 -translate-x-10 xl:-translate-x-14 -translate-y-4 -rotate-6 bg-white p-2 pb-4 rounded-xl shadow-[0_22px_50px_-12px_rgba(4,27,74,0.55)] w-44 xl:w-52">
                <img
                  src={loginSantoriniImg}
                  alt="Santorini blue domes at sunset"
                  className="w-full h-52 xl:h-60 object-cover rounded-lg"
                />
              </div>

              {/* Polaroid 2: Green mountain valley (top-right behind) */}
              <div className="absolute z-10 top-6 right-2 xl:right-8 rotate-6 bg-white p-2 pb-3.5 rounded-xl shadow-[0_18px_40px_-12px_rgba(4,27,74,0.45)] w-40 xl:w-48">
                <img
                  src={loginMountainsImg}
                  alt="Scenic green mountain valley"
                  className="w-full h-32 xl:h-36 object-cover rounded-lg"
                />
              </div>

              {/* Polaroid 3: Tropical beach (bottom-right overlapping) */}
              <div className="absolute z-30 bottom-4 right-8 xl:right-14 -rotate-3 bg-white p-2 pb-3.5 rounded-xl shadow-[0_22px_45px_-12px_rgba(4,27,74,0.5)] w-44 xl:w-48">
                <img
                  src={loginBeachImg}
                  alt="Tropical sandy beach with palm trees"
                  className="w-full h-32 xl:h-36 object-cover rounded-lg"
                />
              </div>
            </div>
          </div>

          {/* Handwritten tagline at bottom */}
          <div className="relative z-20 pb-2">
            <p className="font-script text-3xl sm:text-[34px] font-bold tracking-wide text-white drop-shadow-sm inline-block">
              Explore · Remember · Share
            </p>
            <svg
              aria-hidden="true"
              viewBox="0 0 180 12"
              className="block w-40 h-3 -mt-1 ml-12"
            >
              <path
                d="M2,9 Q85,2 178,6"
                fill="none"
                stroke="#FBBF24"
                strokeWidth="3.5"
                strokeLinecap="round"
              />
            </svg>
          </div>
        </section>

        {/* Right section (~38%) – Soft lavender background + centered login card */}
        <section className="relative lg:w-[38%] flex-1 flex items-center justify-center p-6 sm:p-10 lg:px-8 lg:py-10 bg-gradient-to-br from-[#EDF2FF] via-[#F2EFFF] to-[#E2E8FF] overflow-hidden">
          {/* Decorative top-right location pin & dotted path */}
          <div
            aria-hidden="true"
            className="hidden sm:block pointer-events-none absolute top-6 right-0 w-36 h-24 opacity-60"
          >
            <MapPin className="h-8 w-8 text-[#60A5FA] fill-[#DBEAFE] absolute top-1 left-2" />
            <svg viewBox="0 0 140 60" className="w-full h-full">
              <path
                d="M22,22 Q80,5 140,35"
                fill="none"
                stroke="#93C5FD"
                strokeWidth="2"
                strokeDasharray="5 5"
              />
            </svg>
          </div>

          {/* Subtle palm-tree silhouette at bottom-right */}
          <svg
            aria-hidden="true"
            viewBox="0 0 140 180"
            className="hidden sm:block pointer-events-none absolute bottom-0 right-0 w-28 sm:w-32 h-40 text-[#8B5CF6]/20"
            fill="currentColor"
          >
            <path d="M98,180 C94,135 90,100 84,65 C88,65 92,65 94,65 C100,102 106,138 112,180 Z" />
            <path d="M88,68 C68,52 44,50 22,64 C44,58 64,62 84,74 Z" />
            <path d="M88,66 C66,40 42,26 16,30 C42,36 62,48 82,70 Z" />
            <path d="M88,65 C82,34 68,14 48,4 C66,22 76,42 84,68 Z" />
            <path d="M90,65 C100,36 116,18 136,12 C118,28 106,46 94,69 Z" />
            <path d="M92,68 C110,50 128,44 140,48 C126,54 110,60 94,74 Z" />
            <path d="M46,180 C44,155 40,136 34,116 C37,116 39,116 41,116 C47,136 52,155 54,180 Z" />
            <path d="M38,118 C22,108 10,108 0,116 C12,113 24,114 36,122 Z" />
            <path d="M38,116 C28,96 14,88 0,90 C14,96 26,104 36,120 Z" />
            <path d="M40,116 C48,98 62,92 74,94 C62,100 50,108 42,120 Z" />
          </svg>

          {/* White rounded login card */}
          <form
            onSubmit={handleAuthSubmit}
            className="relative z-10 w-full max-w-[500px] bg-white px-8 py-10 sm:px-12 sm:py-12 rounded-[32px] border border-white/80 shadow-[0_24px_65px_-16px_rgba(67,56,202,0.20)] space-y-6"
          >
            {/* Gradient Welcome Back badge */}
            <div>
              <span className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-gradient-to-r from-[#FFF1EB] via-[#FFE8D6] to-[#F3E8FF] text-[#1E293B] text-[13px] font-bold shadow-2xs">
                <Sparkles className="h-4 w-4 text-[#F59E0B]" />
                {authMode === "login" ? "Welcome Back" : "Join TripTales AI"}
              </span>
            </div>

            {/* Heading + subtitle */}
            <div className="space-y-2">
              <h1 className="text-[32px] sm:text-[38px] font-extrabold text-[#0F172A] tracking-tight leading-[1.15]">
                {authMode === "login" ? (
                  <>
                    Sign in to your{" "}
                    <span className="block bg-gradient-to-r from-[#0EA5E9] via-[#4F46E5] to-[#9333EA] bg-clip-text text-transparent">
                      Travel Studio
                    </span>
                  </>
                ) : (
                  <>
                    Create your{" "}
                    <span className="block bg-gradient-to-r from-[#0EA5E9] via-[#4F46E5] to-[#9333EA] bg-clip-text text-transparent">
                      TripTales account
                    </span>
                  </>
                )}
              </h1>
              <p className="text-base font-medium text-slate-600">
                {authMode === "login"
                  ? "Continue your travel story"
                  : "Start turning your travel memories into keepsakes"}
              </p>
            </div>

            {/* Input fields */}
            <div className="space-y-4 pt-1">
              {authMode === "register" && (
                <div className="relative">
                  <Camera className="h-5 w-5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    required
                    placeholder="Full name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full h-14 rounded-xl border border-slate-200 bg-white pl-12 pr-4 text-base font-medium text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:border-[#6366F1] focus:ring-4 focus:ring-[#6366F1]/10 transition-all"
                  />
                </div>
              )}

              <div className="relative">
                <Mail className="h-5 w-5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="email"
                  required
                  placeholder="Email address"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full h-14 rounded-xl border border-slate-200 bg-white pl-12 pr-4 text-base font-medium text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:border-[#6366F1] focus:ring-4 focus:ring-[#6366F1]/10 transition-all"
                />
              </div>

              <div className="relative">
                <Lock className="h-5 w-5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={8}
                  placeholder="Password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full h-14 rounded-xl border border-slate-200 bg-white pl-12 pr-12 text-base font-medium text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:border-[#6366F1] focus:ring-4 focus:ring-[#6366F1]/10 transition-all"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 focus:outline-none transition-colors"
                >
                  {showPassword ? <Eye className="h-5 w-5" /> : <EyeOff className="h-5 w-5" />}
                </button>
              </div>
            </div>

            {/* Remember me & Forgot password */}
            {authMode === "login" && (
              <div className="flex items-center justify-between text-sm">
                <label className="inline-flex items-center gap-2 cursor-pointer select-none text-slate-600 font-medium">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-[#6366F1] focus:ring-[#6366F1]"
                  />
                  <span>Remember me</span>
                </label>
                <button
                  type="button"
                  onClick={() =>
                    setAuthNotice(
                      "Password reset email is not configured in this environment. Please contact your administrator."
                    )
                  }
                  className="font-semibold text-[#7C3AED] hover:text-[#4F46E5] hover:underline focus:outline-none transition-colors"
                >
                  Forgot password?
                </button>
              </div>
            )}

            {authNotice && (
              <p className="text-sm font-medium text-[#3730A3] bg-[#EEF2FF] border border-[#C7D2FE] rounded-xl px-4 py-2.5">
                {authNotice}
              </p>
            )}

            {authError && (
              <p className="text-sm font-semibold text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-4 py-3">
                {authError}
              </p>
            )}

            {/* Primary gradient Sign In button */}
            <button
              type="submit"
              disabled={authLoading}
              className="w-full h-14 sm:h-[58px] inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-[#00B4D8] via-[#2563EB] to-[#7C3AED] text-white text-[17px] font-bold shadow-[0_12px_28px_-8px_rgba(79,70,229,0.55)] hover:brightness-105 hover:-translate-y-0.5 active:translate-y-0 focus:outline-none focus:ring-4 focus:ring-[#6366F1]/25 disabled:opacity-50 disabled:hover:translate-y-0 transition-all"
            >
              <LogIn className="h-5 w-5" />
              <span>
                {authLoading
                  ? "Please wait..."
                  : authMode === "login"
                    ? "Sign In"
                    : "Create account"}
              </span>
            </button>

            {/* Divider with "or" */}
            <div className="flex items-center gap-3 pt-1">
              <div className="flex-1 h-px bg-slate-200" />
              <span className="text-xs font-semibold text-slate-500">or</span>
              <div className="flex-1 h-px bg-slate-200" />
            </div>

            {/* Registration link */}
            <p className="text-sm sm:text-[15px] font-medium text-center text-slate-600">
              {authMode === "login" ? "New to TripTales AI?" : "Already have an account?"}{" "}
              <button
                type="button"
                onClick={() => {
                  setAuthMode(authMode === "login" ? "register" : "login");
                  setAuthError("");
                  setAuthNotice("");
                }}
                className="text-[#7C3AED] font-bold hover:text-[#4F46E5] hover:underline focus:outline-none transition-colors"
              >
                {authMode === "login" ? "Create an account" : "Sign In"}
              </button>
            </p>
          </form>
        </section>
      </div>
    );
  }

  const selectedTrip = trips.find((t) => t.id === selectedTripId) || null;

  function renderPage() {
    switch (activePage) {
      case "dashboard":
        return (
          <Dashboard
            token={token}
            trips={trips}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "trips":
        return (
          <Trips
            token={token}
            trips={trips}
            selectedTripId={selectedTripId}
            onSelectTrip={(id) => {
              setSelectedTripId(id);
              setActivePage("dashboard");
            }}
            onTripsChanged={loadWorkspace}
          />
        );
      case "upload":
        return (
          <UploadMemories
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "gallery":
        return (
          <MemoryGallery
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "search":
        return (
          <MemoryGallery
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "albums":
      case "timeline":
        return (
          <Timeline
            token={token}
            trips={trips}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "highlights":
        return (
          <Highlights
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "stories":
        return (
          <Stories
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "journal":
        return (
          <Journal
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "social":
        return (
          <SocialMediaQuotes
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      case "presentation":
        return (
          <TravelPresentation
            token={token}
            selectedTrip={selectedTrip}
            onNavigate={setActivePage}
          />
        );
      default:
        return null;
    }
  }

  return (
    <div className="min-h-screen bg-[#FFF8EE] flex w-full">
      <Sidebar
        activePage={activePage}
        onNavigate={setActivePage}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0 lg:pl-[310px]">
        <Header
          user={user}
          trips={trips}
          selectedTripId={selectedTripId}
          onSelectTrip={setSelectedTripId}
          onLogout={() => handleLogout()}
          onOpenMobileMenu={() => setMobileOpen(true)}
        />

        <main className="flex-1 w-full px-4 sm:px-6 lg:px-8 xl:px-10 py-6 lg:py-8">
          {renderPage()}
        </main>
      </div>
    </div>
  );
}
