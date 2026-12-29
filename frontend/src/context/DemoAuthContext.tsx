import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiClient, ApiError } from '../services/apiClient';
import { useAuth } from './AuthContext';
import type { DemoActor, SystemInfoResponse } from '../types/api';

export type BackendConnectionStatus = 'checking' | 'connected' | 'unreachable';

interface DemoAuthContextValue {
  backendStatus: BackendConnectionStatus;
  backendError: string | null;
  systemInfo: SystemInfoResponse | null;
  /** Always false: testing/demo login bypasses are disabled in the application UI. */
  devIdentityEnabled: boolean;
  actor: DemoActor | null;
  selectActor: (actor: DemoActor) => void;
  clearActor: () => void;
  refreshConnection: () => Promise<void>;
}

const DemoAuthContext = createContext<DemoAuthContextValue | null>(null);

export function DemoAuthProvider({
  children,
}: {
  children: React.ReactNode;
}): React.ReactElement {
  const { isAuthenticated, user, accountType, fullName, serverRoleReady } = useAuth();
  const [backendStatus, setBackendStatus] = useState<BackendConnectionStatus>('checking');
  const [backendError, setBackendError] = useState<string | null>(null);
  const [systemInfo, setSystemInfo] = useState<SystemInfoResponse | null>(null);

  // Actor is derived strictly from the verified authenticated Supabase session
  // (apiClient attaches the real Supabase Bearer JWT on every API call).
  const actor = useMemo<DemoActor | null>(() => {
    if (isAuthenticated && user && accountType && serverRoleReady) {
      return {
        actorId: user.id,
        role: accountType,
        label: fullName || user.email || user.id,
      };
    }
    return null;
  }, [isAuthenticated, user, accountType, fullName, serverRoleReady]);

  const refreshConnection = useCallback(async () => {
    setBackendStatus('checking');
    setBackendError(null);
    try {
      const info = await apiClient.getSystemInfo();
      setSystemInfo(info);
      setBackendStatus('connected');
    } catch (err) {
      setBackendStatus('unreachable');
      setSystemInfo(null);
      setBackendError(
        err instanceof ApiError
          ? err.detail
          : 'Unable to reach Classora backend API.'
      );
    }
  }, []);

  useEffect(() => {
    void refreshConnection();
  }, [refreshConnection]);

  const selectActor = useCallback((_nextActor: DemoActor) => {
    // No-op: authentication bypasses are disabled.
  }, []);

  const clearActor = useCallback(() => {
    try {
      sessionStorage.removeItem('nyayamath_dev_demo_actor');
    } catch {
      // Ignore storage errors
    }
  }, []);

  return (
    <DemoAuthContext.Provider
      value={{
        backendStatus,
        backendError,
        systemInfo,
        devIdentityEnabled: false,
        actor,
        selectActor,
        clearActor,
        refreshConnection,
      }}
    >
      {children}
    </DemoAuthContext.Provider>
  );
}

export function useDemoAuth(): DemoAuthContextValue {
  const ctx = useContext(DemoAuthContext);
  if (!ctx) {
    throw new Error('useDemoAuth must be used inside DemoAuthProvider');
  }
  return ctx;
}
