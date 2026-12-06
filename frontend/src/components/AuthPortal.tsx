import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertCircle,
  ArrowRight,
  Brain,
  CarFront,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  MapPin,
  Phone,
  ShieldCheck,
  Sparkles,
  User,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { AuthTokenResponse } from "@/types/parking";

interface AuthPortalProps {
  initialMode?: "login" | "signup";
  redirectNotice?: string | null;
  onAuthenticated: (session: AuthTokenResponse, rememberMe: boolean) => void;
}

const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
const PHONE_RE = /^\+?[0-9]{10,15}$/;

export function AuthPortal({
  initialMode = "login",
  redirectNotice = null,
  onAuthenticated,
}: AuthPortalProps) {
  const [mode, setMode] = useState<"login" | "signup">(initialMode);
  const [showForgot, setShowForgot] = useState(false);

  // Login form state
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [showLoginPw, setShowLoginPw] = useState(false);

  // Signup form state
  const [fullName, setFullName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showRegPw, setShowRegPw] = useState(false);
  const [showConfirmPw, setShowConfirmPw] = useState(false);

  // Forgot password state
  const [forgotEmail, setForgotEmail] = useState("");
  const [forgotMessage, setForgotMessage] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const validatePasswordStrength = (pw: string): string | null => {
    if (pw.length < 8) return "Password must be at least 8 characters long.";
    if (!/[A-Z]/.test(pw)) return "Password must include at least one uppercase letter.";
    if (!/[a-z]/.test(pw)) return "Password must include at least one lowercase letter.";
    if (!/[0-9]/.test(pw)) return "Password must include at least one number.";
    if (!/[^A-Za-z0-9]/.test(pw)) return "Password must include at least one special character.";
    return null;
  };

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);
    const cleanedEmail = loginEmail.trim().toLowerCase();
    if (!cleanedEmail || !loginPassword) {
      setErrorMsg("Enter your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await api.loginUser({
        email: cleanedEmail,
        password: loginPassword,
        remember_me: rememberMe,
      });
      setSuccessMsg(`Welcome back, ${session.user.full_name}. Redirecting...`);
      onAuthenticated(session, rememberMe);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    if (fullName.trim().length < 2) {
      setErrorMsg("Full name must be at least 2 characters.");
      return;
    }
    if (!EMAIL_RE.test(regEmail.trim())) {
      setErrorMsg("Please enter a valid email address.");
      return;
    }
    const cleanPhone = phone.replace(/[\s\-()]+/g, "");
    if (!PHONE_RE.test(cleanPhone)) {
      setErrorMsg("Enter a valid mobile number (10–15 digits, optional leading '+').");
      return;
    }
    const pwErr = validatePasswordStrength(regPassword);
    if (pwErr) {
      setErrorMsg(pwErr);
      return;
    }
    if (regPassword !== confirmPassword) {
      setErrorMsg("Password and confirm password do not match.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await api.registerUser({
        full_name: fullName.trim(),
        email: regEmail.trim().toLowerCase(),
        phone: cleanPhone,
        password: regPassword,
        confirm_password: confirmPassword,
      });
      setSuccessMsg("Account created successfully! Signing you in...");
      onAuthenticated(session, true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setForgotMessage(null);
    if (!EMAIL_RE.test(forgotEmail.trim())) {
      setErrorMsg("Enter a valid email address for password recovery.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.forgotPassword(forgotEmail.trim());
      setForgotMessage(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Request failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#04070f] text-slate-100">
      {/* Smart-city atmospheric parking backdrop */}
      <div className="pointer-events-none absolute inset-0">
        <img
          src="/images/hero-parking.jpg"
          alt="Illuminated modern urban highway and smart parking deck"
          className="h-full w-full object-cover opacity-30"
        />
        <div className="absolute inset-0 bg-gradient-to-br from-[#04070f]/95 via-[#071022]/85 to-[#040812]/95" />
        <div className="asphalt-grid absolute inset-0 opacity-35" />
      </div>

      <div className="relative mx-auto flex min-h-screen max-w-6xl flex-col justify-center px-4 py-10 sm:px-6 lg:grid lg:grid-cols-12 lg:items-center lg:gap-10">
        {/* Left: Branding, Ambience & Smart Mobility Highlights */}
        <motion.div
          initial={{ opacity: 0, x: -18 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.45 }}
          className="mb-8 space-y-6 lg:col-span-6 lg:mb-0"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 to-blue-600 text-slate-950 shadow-xl shadow-cyan-500/30">
              <CarFront className="h-6 w-6" />
            </div>
            <div>
              <span className="font-display text-2xl font-extrabold tracking-tight text-white">
                ParkSmart <span className="text-cyan-400">AI</span>
              </span>
              <p className="text-xs font-medium tracking-wide text-cyan-300">
                Find Your Space. Park Smarter.
              </p>
            </div>
          </div>

          <div className="space-y-3">
            <Badge variant="default" className="gap-1.5">
              <Sparkles className="h-3.5 w-3.5" />
              Intelligent Urban Mobility Platform
            </Badge>
            <h1 className="font-display text-3xl font-extrabold leading-tight tracking-tight text-white sm:text-5xl">
              Autonomous Parking{" "}
              <span className="bg-gradient-to-r from-cyan-400 via-sky-400 to-blue-500 bg-clip-text text-transparent">
                Discovery &amp; Booking
              </span>
            </h1>
            <p className="max-w-xl text-sm leading-relaxed text-slate-300 sm:text-base">
              Real-time Bengaluru parking discovery, Random Forest congestion forecasting, quiet
              inner-road recommendations, and instant slot reservations with deferred payment.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-800/80 bg-slate-900/60 p-3.5 backdrop-blur-md">
              <MapPin className="h-5 w-5 text-cyan-400" />
              <p className="mt-2 text-xs font-semibold text-white">Live Map Sync</p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                28 Bengaluru localities &amp; quiet inner-road discovery
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800/80 bg-slate-900/60 p-3.5 backdrop-blur-md">
              <Brain className="h-5 w-5 text-blue-400" />
              <p className="mt-2 text-xs font-semibold text-white">AI &amp; ML Scoring</p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Utility ranking with automated backup re-planning
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800/80 bg-slate-900/60 p-3.5 backdrop-blur-md">
              <ShieldCheck className="h-5 w-5 text-emerald-400" />
              <p className="mt-2 text-xs font-semibold text-white">Zero Prepayment</p>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Reserve numbered slots with instant QR gate passes
              </p>
            </div>
          </div>
        </motion.div>

        {/* Right: Glassmorphism Login / Sign Up Card */}
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.08 }}
          className="lg:col-span-6"
        >
          <div className="rounded-3xl border border-cyan-500/25 bg-slate-900/75 p-6 shadow-2xl shadow-cyan-950/40 backdrop-blur-xl sm:p-8">
            {/* Mode Switcher */}
            <div className="mb-6 grid grid-cols-2 gap-1.5 rounded-xl border border-slate-800 bg-slate-950/80 p-1">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setShowForgot(false);
                  setErrorMsg(null);
                  setSuccessMsg(null);
                }}
                className={`rounded-lg py-2 text-sm font-semibold transition-all ${
                  mode === "login"
                    ? "bg-gradient-to-r from-cyan-400 to-blue-500 text-slate-950 shadow-md"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Login
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("signup");
                  setShowForgot(false);
                  setErrorMsg(null);
                  setSuccessMsg(null);
                }}
                className={`rounded-lg py-2 text-sm font-semibold transition-all ${
                  mode === "signup"
                    ? "bg-gradient-to-r from-cyan-400 to-blue-500 text-slate-950 shadow-md"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Sign Up
              </button>
            </div>

            {redirectNotice && (
              <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-3 text-xs text-cyan-100">
                <Lock className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                <span>{redirectNotice}</span>
              </div>
            )}

            {errorMsg && (
              <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <span>{errorMsg}</span>
              </div>
            )}

            {successMsg && (
              <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                <span>{successMsg}</span>
              </div>
            )}

            <AnimatePresence mode="wait">
              {showForgot ? (
                <motion.form
                  key="forgot"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  onSubmit={handleForgotSubmit}
                  className="space-y-4"
                >
                  <div>
                    <h2 className="font-display text-xl font-bold text-white">Reset Password</h2>
                    <p className="text-xs text-slate-400">
                      Enter your registered email address to request password recovery.
                    </p>
                  </div>
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-300" htmlFor="forgot-email">
                      Email Address
                    </label>
                    <div className="relative">
                      <Mail className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <Input
                        id="forgot-email"
                        type="email"
                        required
                        placeholder="you@example.com"
                        value={forgotEmail}
                        onChange={(e) => setForgotEmail(e.target.value)}
                        className="pl-9"
                      />
                    </div>
                  </div>
                  {forgotMessage && (
                    <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-3 text-xs text-cyan-100">
                      {forgotMessage}
                    </div>
                  )}
                  <div className="flex gap-2">
                    <Button type="submit" className="flex-1" disabled={submitting}>
                      {submitting ? "Submitting..." : "Request Recovery"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => {
                        setShowForgot(false);
                        setForgotMessage(null);
                        setErrorMsg(null);
                      }}
                    >
                      Back to Login
                    </Button>
                  </div>
                </motion.form>
              ) : mode === "login" ? (
                <motion.form
                  key="login"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  onSubmit={handleLoginSubmit}
                  className="space-y-4"
                >
                  <div>
                    <h2 className="font-display text-xl font-bold text-white">
                      Sign in to ParkSmart AI
                    </h2>
                    <p className="text-xs text-slate-400">
                      Access AI recommendations, live maps, reservations, and your bookings.
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-300" htmlFor="login-email">
                      Email Address
                    </label>
                    <div className="relative">
                      <Mail className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <Input
                        id="login-email"
                        type="email"
                        autoComplete="email"
                        required
                        placeholder="driver@example.com"
                        value={loginEmail}
                        onChange={(e) => setLoginEmail(e.target.value)}
                        className="pl-9"
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-300" htmlFor="login-password">
                      Password
                    </label>
                    <div className="relative">
                      <KeyRound className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <Input
                        id="login-password"
                        type={showLoginPw ? "text" : "password"}
                        autoComplete="current-password"
                        required
                        placeholder="Enter your password"
                        value={loginPassword}
                        onChange={(e) => setLoginPassword(e.target.value)}
                        className="pl-9 pr-10"
                      />
                      <button
                        type="button"
                        onClick={() => setShowLoginPw((v) => !v)}
                        className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-200"
                        aria-label={showLoginPw ? "Hide password" : "Show password"}
                      >
                        {showLoginPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs">
                    <label className="flex cursor-pointer items-center gap-2 text-slate-300">
                      <input
                        type="checkbox"
                        checked={rememberMe}
                        onChange={(e) => setRememberMe(e.target.checked)}
                        className="accent-cyan-400"
                      />
                      Remember me
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setShowForgot(true);
                        setErrorMsg(null);
                      }}
                      className="text-cyan-400 hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>

                  <Button type="submit" className="w-full" disabled={submitting}>
                    {submitting ? "Signing in..." : "Login to ParkSmart AI"}
                    <ArrowRight className="h-4 w-4" />
                  </Button>

                  <p className="text-center text-xs text-slate-400">
                    New to ParkSmart AI?{" "}
                    <button
                      type="button"
                      onClick={() => {
                        setMode("signup");
                        setErrorMsg(null);
                      }}
                      className="font-semibold text-cyan-400 hover:underline"
                    >
                      Create an account
                    </button>
                  </p>
                </motion.form>
              ) : (
                <motion.form
                  key="signup"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  onSubmit={handleSignupSubmit}
                  className="space-y-3.5"
                >
                  <div>
                    <h2 className="font-display text-xl font-bold text-white">
                      Create Your Account
                    </h2>
                    <p className="text-xs text-slate-400">
                      Sign up to discover Bengaluru parking and reserve slots instantly.
                    </p>
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-medium text-slate-300" htmlFor="reg-name">
                      Full Name
                    </label>
                    <div className="relative">
                      <User className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                      <Input
                        id="reg-name"
                        type="text"
                        required
                        placeholder="Aarav Sharma"
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        className="pl-9"
                      />
                    </div>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <label className="text-xs font-medium text-slate-300" htmlFor="reg-email">
                        Email Address
                      </label>
                      <div className="relative">
                        <Mail className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                        <Input
                          id="reg-email"
                          type="email"
                          required
                          placeholder="you@example.com"
                          value={regEmail}
                          onChange={(e) => setRegEmail(e.target.value)}
                          className="pl-9"
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-medium text-slate-300" htmlFor="reg-phone">
                        Mobile Number
                      </label>
                      <div className="relative">
                        <Phone className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                        <Input
                          id="reg-phone"
                          type="tel"
                          required
                          placeholder="+91 9876543210"
                          value={phone}
                          onChange={(e) => setPhone(e.target.value)}
                          className="pl-9"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <label className="text-xs font-medium text-slate-300" htmlFor="reg-pw">
                        Password
                      </label>
                      <div className="relative">
                        <Input
                          id="reg-pw"
                          type={showRegPw ? "text" : "password"}
                          required
                          placeholder="Min 8 chars + symbol"
                          value={regPassword}
                          onChange={(e) => setRegPassword(e.target.value)}
                          className="pr-9"
                        />
                        <button
                          type="button"
                          onClick={() => setShowRegPw((v) => !v)}
                          className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-200"
                          aria-label={showRegPw ? "Hide password" : "Show password"}
                        >
                          {showRegPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-medium text-slate-300" htmlFor="reg-confirm">
                        Confirm Password
                      </label>
                      <div className="relative">
                        <Input
                          id="reg-confirm"
                          type={showConfirmPw ? "text" : "password"}
                          required
                          placeholder="Repeat password"
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          className="pr-9"
                        />
                        <button
                          type="button"
                          onClick={() => setShowConfirmPw((v) => !v)}
                          className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-200"
                          aria-label={showConfirmPw ? "Hide confirm password" : "Show confirm password"}
                        >
                          {showConfirmPw ? (
                            <EyeOff className="h-4 w-4" />
                          ) : (
                            <Eye className="h-4 w-4" />
                          )}
                        </button>
                      </div>
                    </div>
                  </div>

                  <p className="text-[11px] text-slate-400">
                    Use at least 8 characters with uppercase, lowercase, a number, and a special
                    character.
                  </p>

                  <Button type="submit" className="w-full" disabled={submitting}>
                    {submitting ? "Creating Account..." : "Create Account & Continue"}
                    <ArrowRight className="h-4 w-4" />
                  </Button>

                  <p className="text-center text-xs text-slate-400">
                    Already registered?{" "}
                    <button
                      type="button"
                      onClick={() => {
                        setMode("login");
                        setErrorMsg(null);
                      }}
                      className="font-semibold text-cyan-400 hover:underline"
                    >
                      Sign in here
                    </button>
                  </p>
                </motion.form>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      </div>
    </div>
  );
}
