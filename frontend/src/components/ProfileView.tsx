import { useState } from "react";
import { motion } from "framer-motion";
import {
  CheckCircle2,
  KeyRound,
  ListChecks,
  LogOut,
  Mail,
  Phone,
  Save,
  ShieldCheck,
  User,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { UserAccount } from "@/types/parking";

interface ProfileViewProps {
  user: UserAccount;
  authToken: string;
  onUserUpdated: (user: UserAccount) => void;
  onGoBookings: () => void;
  onLogout: () => void;
  onNotify: (kind: "success" | "error" | "info", text: string) => void;
}

export function ProfileView({
  user,
  authToken,
  onUserUpdated,
  onGoBookings,
  onLogout,
  onNotify,
}: ProfileViewProps) {
  const [fullName, setFullName] = useState(user.full_name);
  const [phone, setPhone] = useState(user.phone ?? "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword && newPassword !== confirmNewPassword) {
      onNotify("error", "New password and confirmation do not match.");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateUserProfile(
        {
          full_name: fullName.trim(),
          phone: phone.trim(),
          current_password: currentPassword || undefined,
          new_password: newPassword || undefined,
        },
        authToken,
      );
      onUserUpdated(updated);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      onNotify("success", "Profile settings updated successfully.");
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Could not update profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="mx-auto max-w-3xl space-y-6 pb-12"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-white sm:text-3xl">
            Account &amp; Profile Settings
          </h1>
          <p className="text-sm text-slate-400">
            Manage your registered driver details, contact number, and security credentials.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onGoBookings}>
            <ListChecks className="h-4 w-4 text-cyan-400" />
            My Bookings
          </Button>
          <Button variant="destructive" onClick={onLogout}>
            <LogOut className="h-4 w-4" />
            Logout
          </Button>
        </div>
      </div>

      <Card className="border-slate-800/90 bg-slate-900/80">
        <CardHeader className="border-b border-slate-800/80 pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-blue-600 font-display text-lg font-bold text-slate-950">
                {user.full_name.slice(0, 1).toUpperCase()}
              </div>
              <div>
                <CardTitle className="text-lg text-white">{user.full_name}</CardTitle>
                <CardDescription className="flex items-center gap-1.5">
                  <Mail className="h-3.5 w-3.5 text-cyan-400" />
                  {user.email}
                </CardDescription>
              </div>
            </div>
            <Badge variant={user.role.toUpperCase() === "ADMIN" ? "low" : "default"}>
              <ShieldCheck className="h-3.5 w-3.5" />
              Role: {user.role.toUpperCase()}
            </Badge>
          </div>
        </CardHeader>

        <CardContent className="pt-5">
          <form onSubmit={handleSave} className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="flex items-center gap-1 text-xs font-medium text-slate-300">
                  <User className="h-3.5 w-3.5 text-cyan-400" /> Full Name
                </label>
                <Input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <label className="flex items-center gap-1 text-xs font-medium text-slate-300">
                  <Phone className="h-3.5 w-3.5 text-cyan-400" /> Mobile Number
                </label>
                <Input
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91 9876543210"
                />
              </div>
            </div>

            <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-white">
                <KeyRound className="h-4 w-4 text-cyan-400" />
                Change Password (optional)
              </p>
              <div className="grid gap-3 sm:grid-cols-3">
                <Input
                  type="password"
                  placeholder="Current password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                />
                <Input
                  type="password"
                  placeholder="New password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
                <Input
                  type="password"
                  placeholder="Confirm new password"
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                />
              </div>
            </div>

            <div className="flex items-center justify-between gap-3">
              <span className="flex items-center gap-1 text-xs text-slate-400">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                Member ID #{user.user_id}
              </span>
              <Button type="submit" disabled={saving}>
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Save Profile Changes"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </motion.div>
  );
}
