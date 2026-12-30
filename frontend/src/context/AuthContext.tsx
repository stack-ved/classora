import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { AuthError, Session, User } from '@supabase/supabase-js';
import {
  isSupabaseConfigured,
  supabase,
  supabasePublishableKey,
  supabaseUrl,
} from '../lib/supabaseClient';
import { apiClient } from '../services/apiClient';

/**
 * Public onboarding account type for presentation and dashboard routing ONLY.
 * SECURITY NOTE: Never treat user_metadata as trusted backend authorization.
 * Administrator roles are strictly forbidden during public registration.
 */
export type AccountType = 'student' | 'teacher' | 'guardian' | 'administrator';

export interface SignUpParams {
  fullName: string;
  email: string;
  password: string;
  accountType: AccountType;
  guardianName?: string;
  guardianEmail?: string;
  guardianWhatsAppNumber?: string;
  whatsappConsentGranted?: boolean;
}

export interface SignUpOutcome {
  error: string | null;
  needsEmailConfirmation: boolean;
  needsGuardianVerification?: boolean;
  alreadyRegistered?: boolean;
}

export interface AuthActionOutcome {
  error: string | null;
}

interface AuthContextValue {
  isConfigured: boolean;
  loading: boolean;
  session: Session | null;
  user: User | null;
  isAuthenticated: boolean;
  /** Presentation/onboarding account type (student | teacher | null if onboarding incomplete). */
  accountType: AccountType | null;
  fullName: string;
  serverRoleReady: boolean;
  isPasswordRecovery: boolean;
  signUpWithEmail: (params: SignUpParams) => Promise<SignUpOutcome>;
  signInWithEmail: (email: string, password: string) => Promise<AuthActionOutcome>;
  signInWithGoogle: () => Promise<AuthActionOutcome>;
  sendPasswordReset: (email: string) => Promise<AuthActionOutcome>;
  updatePassword: (newPassword: string) => Promise<AuthActionOutcome>;
  completeOnboarding: (accountType: AccountType, fullName?: string) => Promise<AuthActionOutcome>;
  signOut: () => Promise<void>;
  clearPasswordRecovery: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function extractSafeAccountType(user: User | null): AccountType | null {
  if (user?.app_metadata?.role === 'administrator') {
    return 'administrator';
  }
  const raw = user?.user_metadata?.account_type;
  if (raw === 'student' || raw === 'teacher' || raw === 'guardian') {
    return raw;
  }
  return null;
}

function extractFullName(user: User | null): string {
  const meta = user?.user_metadata;
  const candidate = meta?.full_name || meta?.name || user?.email?.split('@')[0] || '';
  return typeof candidate === 'string' ? candidate.trim() : '';
}

function formatAuthError(err: AuthError | null, fallback: string): string {
  if (!err) return fallback;
  const msg = err.message || fallback;
  const lower = msg.toLowerCase();
  if (lower.includes('invalid login credentials')) {
    return 'Incorrect email or password. Please check your credentials and try again.';
  }
  if (lower.includes('email not confirmed')) {
    return 'Please verify your email address using the confirmation link we sent before signing in.';
  }
  if (lower.includes('user already registered') || lower.includes('already been registered')) {
    return 'An account with this email already exists. Please sign in or reset your password.';
  }
  if (lower.includes('rate limit') || lower.includes('too many requests')) {
    return 'Too many attempts. Please wait a moment before trying again.';
  }
  if (lower.includes('provider is not enabled') || lower.includes('unsupported provider')) {
    return 'Google sign-in is not yet enabled in the Supabase project Auth providers configuration.';
  }
  return msg;
}

export function AuthProvider({ children }: { children: React.ReactNode }): React.ReactElement {
  const [loading, setLoading] = useState<boolean>(isSupabaseConfigured);
  const [session, setSession] = useState<Session | null>(null);
  const [serverRoleReady, setServerRoleReady] = useState<boolean>(false);
  const [isPasswordRecovery, setIsPasswordRecovery] = useState<boolean>(false);

  useEffect(() => {
    if (!supabase) {
      setLoading(false);
      return;
    }

    let mounted = true;

    // Restore existing session on initial load to avoid auth flicker
    supabase.auth
      .getSession()
      .then(({ data, error }) => {
        if (!mounted) return;
        if (error) {
          setSession(null);
        } else {
          setSession(data.session ?? null);
        }
        setLoading(false);
      })
      .catch(() => {
        if (mounted) {
          setSession(null);
          setLoading(false);
        }
      });

    // Single centralized auth-state subscription (cleaned up on unmount)
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, nextSession) => {
      if (!mounted) return;
      setSession(nextSession ?? null);
      setLoading(false);
      if (event === 'PASSWORD_RECOVERY') {
        setIsPasswordRecovery(true);
      } else if (event === 'SIGNED_OUT') {
        setIsPasswordRecovery(false);
      }
    });

    return () => {
      mounted = false;
      subscription.unsubscribe();
    };
  }, []);

  const signUpWithEmail = useCallback(async (params: SignUpParams): Promise<SignUpOutcome> => {
    if (!supabase) {
      return {
        error: 'Supabase authentication is not configured in this environment.',
        needsEmailConfirmation: false,
      };
    }
    const safeType: AccountType =
      params.accountType === 'teacher'
        ? 'teacher'
        : params.accountType === 'guardian'
          ? 'guardian'
          : 'student';
    const { data, error } = await supabase.auth.signUp({
      email: params.email.trim().toLowerCase(),
      password: params.password,
      options: {
        emailRedirectTo: `${window.location.origin}/auth/callback`,
        data: {
          full_name: params.fullName.trim(),
          account_type: safeType,
          ...(safeType === 'student' && params.guardianEmail
            ? {
                pending_guardian_name: (params.guardianName || '').trim(),
                pending_guardian_email: params.guardianEmail.trim().toLowerCase(),
              }
            : {}),
        },
      },
    });

    if (error) {
      const msg = formatAuthError(error, 'Unable to create account.');
      return {
        error: msg,
        needsEmailConfirmation: false,
        alreadyRegistered: msg.toLowerCase().includes('already exists'),
      };
    }

    // Supabase returns a user with empty identities array when email is already registered (with confirmation on)
    if (data.user && Array.isArray(data.user.identities) && data.user.identities.length === 0) {
      return {
        error: 'An account with this email already exists. Please sign in or reset your password.',
        needsEmailConfirmation: false,
        alreadyRegistered: true,
      };
    }

    if (safeType === 'student' && params.guardianEmail && params.guardianName) {
      const pendingGuardianPayload = {
        student_name: params.fullName.trim(),
        guardian_name: params.guardianName.trim(),
        guardian_email: params.guardianEmail.trim().toLowerCase(),
      };
      try {
        sessionStorage.setItem(
          'classora_pending_guardian',
          JSON.stringify(pendingGuardianPayload)
        );
      } catch {
        // Ignore storage errors in private browsing
      }
      if (data.session) {
        try {
          await apiClient.provisionInitialRole('student');
        } catch {
          // Role may already exist
        }
        try {
          await apiClient.initiateGuardianVerification(pendingGuardianPayload);
        } catch {
          // Pending screen will allow retry/resend
        }
      }
    }

    return {
      error: null,
      needsEmailConfirmation: !data.session,
      needsGuardianVerification: safeType === 'student',
    };
  }, []);

  const signInWithEmail = useCallback(
    async (email: string, password: string): Promise<AuthActionOutcome> => {
      if (!supabase) {
        return { error: 'Supabase authentication is not configured in this environment.' };
      }
      const { error } = await supabase.auth.signInWithPassword({
        email: email.trim().toLowerCase(),
        password,
      });
      if (error) {
        return { error: formatAuthError(error, 'Unable to sign in.') };
      }
      return { error: null };
    },
    []
  );

  const signInWithGoogle = useCallback(async (): Promise<AuthActionOutcome> => {
    if (!supabase) {
      return { error: 'Supabase authentication is not configured in this environment.' };
    }
    // Check Supabase public auth settings before redirecting so users never hit a raw 400 JSON page
    try {
      const settingsRes = await fetch(`${supabaseUrl}/auth/v1/settings`, {
        headers: { apikey: supabasePublishableKey },
      });
      if (settingsRes.ok) {
        const cfg = (await settingsRes.json()) as { external?: { google?: boolean } };
        if (cfg.external && cfg.external.google === false) {
          return {
            error:
              'Google sign-in is not enabled yet in Supabase (Auth → Providers → Google). Use Email & Password for now, or enable the Google provider with your Google Cloud OAuth Client ID and Secret.',
          };
        }
      }
    } catch {
      // Proceed to standard OAuth call if settings probe is unreachable
    }
    const { error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: `${window.location.origin}/auth/callback`,
        queryParams: {
          prompt: 'select_account',
        },
      },
    });
    if (error) {
      return { error: formatAuthError(error, 'Unable to start Google sign-in.') };
    }
    return { error: null };
  }, []);

  const sendPasswordReset = useCallback(async (email: string): Promise<AuthActionOutcome> => {
    if (!supabase) {
      return { error: 'Supabase authentication is not configured in this environment.' };
    }
    const { error } = await supabase.auth.resetPasswordForEmail(email.trim().toLowerCase(), {
      redirectTo: `${window.location.origin}/reset-password`,
    });
    if (error) {
      return { error: formatAuthError(error, 'Unable to send password reset email.') };
    }
    return { error: null };
  }, []);

  const updatePassword = useCallback(async (newPassword: string): Promise<AuthActionOutcome> => {
    if (!supabase) {
      return { error: 'Supabase authentication is not configured in this environment.' };
    }
    const { error } = await supabase.auth.updateUser({ password: newPassword });
    if (error) {
      return { error: formatAuthError(error, 'Unable to update password.') };
    }
    setIsPasswordRecovery(false);
    return { error: null };
  }, []);

  const completeOnboarding = useCallback(
    async (accountType: AccountType, fullName?: string): Promise<AuthActionOutcome> => {
      if (!supabase) {
        return { error: 'Supabase authentication is not configured in this environment.' };
      }
      const safeType: AccountType = accountType === 'teacher' ? 'teacher' : 'student';
      const payload: Record<string, string> = { account_type: safeType };
      if (fullName && fullName.trim()) {
        payload.full_name = fullName.trim();
      }
      const { data, error } = await supabase.auth.updateUser({ data: payload });
      if (error) {
        return { error: formatAuthError(error, 'Unable to save account preference.') };
      }
      if (data.user) {
        setSession((prev) => (prev ? { ...prev, user: data.user } : prev));
      }
      // Best-effort server-side initial role provisioning (student/teacher only; never admin)
      try {
        await apiClient.provisionInitialRole(safeType);
      } catch {
        // Non-fatal if backend is offline or role is already provisioned server-side
      }
      return { error: null };
    },
    []
  );

  const signOut = useCallback(async (): Promise<void> => {
    if (!supabase) return;
    await supabase.auth.signOut();
    setSession(null);
    setIsPasswordRecovery(false);
  }, []);

  const clearPasswordRecovery = useCallback(() => {
    setIsPasswordRecovery(false);
  }, []);

  const user = session?.user ?? null;
  const accountType = useMemo(() => extractSafeAccountType(user), [user]);
  const fullName = useMemo(() => extractFullName(user), [user]);

  // Synchronize server-side role record once per authenticated session so existing
  // Google/Email users (e.g. after backend restart) never hit 403 unassigned-role errors.
  useEffect(() => {
    if (!session || !user || !accountType) {
      setServerRoleReady(false);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const me = await apiClient.getAuthMe();
        if (!me.role && (accountType === 'student' || accountType === 'teacher')) {
          await apiClient.provisionInitialRole(accountType);
        }
      } catch {
        // Non-fatal if backend is temporarily unreachable
      } finally {
        if (!cancelled) {
          setServerRoleReady(true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [session?.access_token, user?.id, accountType]);

  const value = useMemo<AuthContextValue>(
    () => ({
      isConfigured: isSupabaseConfigured,
      loading,
      session,
      user,
      isAuthenticated: Boolean(session && user),
      accountType,
      fullName,
      serverRoleReady,
      isPasswordRecovery,
      signUpWithEmail,
      signInWithEmail,
      signInWithGoogle,
      sendPasswordReset,
      updatePassword,
      completeOnboarding,
      signOut,
      clearPasswordRecovery,
    }),
    [
      loading,
      session,
      user,
      accountType,
      fullName,
      serverRoleReady,
      isPasswordRecovery,
      signUpWithEmail,
      signInWithEmail,
      signInWithGoogle,
      sendPasswordReset,
      updatePassword,
      completeOnboarding,
      signOut,
      clearPasswordRecovery,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return ctx;
}
