import React, { useState, useEffect, useCallback } from 'react';
import { AppShell } from './components/layout/AppShell';
import { OverviewPage } from './pages/OverviewPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { InvestigationsPage } from './pages/InvestigationsPage';
import { ForecastsPage } from './pages/ForecastsPage';
import { AskNexusPage } from './pages/AskNexusPage';
import { DataPage } from './pages/DataPage';
import { KnowledgePage } from './pages/KnowledgePage';
import { HistoryPage } from './pages/HistoryPage';
import { LoginPage } from './pages/LoginPage';
import { ForgotPasswordPage } from './pages/ForgotPasswordPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { AcceptInvitationPage } from './pages/AcceptInvitationPage';
import { SignupPage } from './pages/SignupPage';
import { LandingPage } from './pages/LandingPage';
import { OnboardingPage } from './pages/OnboardingPage';
import { BusinessSettingsPage } from './pages/BusinessSettingsPage';
import { ConnectorsPage } from './pages/ConnectorsPage';
import { RetentionPage } from './pages/RetentionPage';
import { PulsePage } from './pages/PulsePage';
import { SettingsPage } from './pages/SettingsPage';
import { AnalystStudioPage } from './pages/AnalystStudioPage';
import { FinanceBrainPage } from './pages/FinanceBrainPage';
import { getHealthStatus } from './services/api';
import { AuthService, UserProfileResponse } from './services/auth';
import { HealthResponse } from './types/api';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { setGlobalCurrency } from './utils/formatters';
import { resolveOrganizationAndBusiness } from './utils/tenantSelection';

export const App: React.FC = () => {
  const [currentRoute, setCurrentRoute] = useState<string>(() => {
    const path = window.location.pathname;
    return path || '/';
  });

  const [activeAskQuery, setActiveAskQuery] = useState<string>('');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(() => AuthService.isAuthenticated());
  const [userProfile, setUserProfile] = useState<UserProfileResponse | null>(null);
  const [activeOrgIdState, setActiveOrgIdState] = useState<string | null>(() => AuthService.getActiveOrgId());
  const [activeBusinessIdState, setActiveBusinessIdState] = useState<string | null>(() => AuthService.getActiveBusinessId());

  // Synchronize browser popstate (back/forward) and auth events
  useEffect(() => {
    const handlePopState = () => {
      setCurrentRoute(window.location.pathname || '/');
      setIsAuthenticated(AuthService.isAuthenticated());
    };
    const handleAuthChange = () => {
      const authed = AuthService.isAuthenticated();
      setIsAuthenticated(authed);
      if (!authed) {
        setUserProfile(null);
        setCurrentRoute('/login');
        if (window.location.pathname !== '/login') {
          window.history.pushState({}, '', '/login');
        }
      }
    };
    window.addEventListener('popstate', handlePopState);
    window.addEventListener('nexus-auth-changed', handleAuthChange);
    return () => {
      window.removeEventListener('popstate', handlePopState);
      window.removeEventListener('nexus-auth-changed', handleAuthChange);
    };
  }, []);

  const handleNavigate = useCallback((route: string) => {
    setCurrentRoute(route);
    if (window.location.pathname !== route) {
      window.history.pushState({}, '', route);
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  const handleTriggerAsk = useCallback(
    (query: string) => {
      setActiveAskQuery(query);
      handleNavigate('/ask');
    },
    [handleNavigate]
  );

  // Load user profile when authenticated
  const loadProfile = useCallback(async () => {
    if (!AuthService.isAuthenticated()) {
      setUserProfile(null);
      return;
    }
    try {
      const p = await AuthService.getMe();
      setUserProfile(p);
    } catch (err) {
      console.warn('Profile load notice:', err);
    }
  }, []);

  useEffect(() => {
    if (isAuthenticated) {
      loadProfile();
    }
  }, [isAuthenticated, loadProfile]);

  // Initial health check
  useEffect(() => {
    getHealthStatus()
      .then((data) => setHealth(data))
      .catch((err) => {
        console.warn('Initial health check notice:', err);
      });
  }, []);

  // Active Organization, Business & Role resolution (top-level to ensure hook order stability)
  const resolvedOrgId = activeOrgIdState || AuthService.getActiveOrgId();
  const resolvedBizId = activeBusinessIdState || AuthService.getActiveBusinessId();
  const { currentOrg, activeBiz } = resolveOrganizationAndBusiness(
    userProfile?.tenants,
    resolvedOrgId,
    resolvedBizId,
  );
  const activeBusinessName = activeBiz?.name || 'Workspace';
  const userRole = currentOrg?.role || 'owner';

  // Synchronize tenant's configured currency unconditionally before any early returns
  useEffect(() => {
    if (activeBiz?.currency) {
      setGlobalCurrency(activeBiz.currency);
    }
  }, [activeBiz?.currency]);

  const handleSwitchOrganization = useCallback((orgId: string) => {
    const targetOrg = userProfile?.tenants?.find((t) => t.organization_id === orgId);
    if (!targetOrg) return;
    AuthService.setActiveOrgId(targetOrg.organization_id);
    setActiveOrgIdState(targetOrg.organization_id);
    const nextBiz = targetOrg.businesses?.[0];
    if (nextBiz) {
      AuthService.setActiveBusinessId(nextBiz.id);
      AuthService.setActiveBusinessName(nextBiz.name);
      setActiveBusinessIdState(nextBiz.id);
    } else {
      AuthService.setActiveBusinessId('');
      AuthService.setActiveBusinessName('');
      setActiveBusinessIdState(null);
    }
    loadProfile();
    window.dispatchEvent(new Event('nexus-business-changed'));
  }, [loadProfile, userProfile?.tenants]);

  const handleSwitchBusiness = useCallback((bizId: string) => {
    const orgBusinesses = currentOrg?.businesses || [];
    const targetBiz = orgBusinesses.find((b) => b.id === bizId);
    if (!targetBiz) return;
    AuthService.setActiveBusinessId(targetBiz.id);
    AuthService.setActiveBusinessName(targetBiz.name);
    setActiveBusinessIdState(targetBiz.id);
    loadProfile();
    window.dispatchEvent(new Event('nexus-business-changed'));
  }, [currentOrg?.businesses, loadProfile]);

  const handleAuthSuccess = () => {
    setIsAuthenticated(true);
    setActiveOrgIdState(AuthService.getActiveOrgId());
    setActiveBusinessIdState(AuthService.getActiveBusinessId());
    loadProfile();
  };

  const handleLogout = () => {
    AuthService.logout();
    setIsAuthenticated(false);
    setActiveOrgIdState(null);
    setActiveBusinessIdState(null);
    setUserProfile(null);
    handleNavigate('/login');
  };

  // Auth Perimeter: Unauthenticated users are gated from workspace routes
  if (!isAuthenticated) {
    if (currentRoute === '/signup') {
      return (
        <SignupPage
          onNavigate={handleNavigate}
          onSignupSuccess={handleAuthSuccess}
        />
      );
    }
    if (currentRoute === '/login') {
      return (
        <LoginPage
          onNavigate={handleNavigate}
          onLoginSuccess={handleAuthSuccess}
        />
      );
    }
    if (currentRoute === '/forgot-password') {
      return <ForgotPasswordPage onNavigate={handleNavigate} />;
    }
    if (currentRoute === '/reset-password') {
      return <ResetPasswordPage onNavigate={handleNavigate} />;
    }
    if (currentRoute === '/accept-invitation') {
      return <AcceptInvitationPage isAuthenticated={false} onNavigate={handleNavigate} />;
    }
    return (
      <LandingPage
        onNavigate={handleNavigate}
        isAuthenticated={false}
      />
    );
  }

  // Full-screen landing page viewable anytime by authenticated users
  if (currentRoute === '/landing') {
    return (
      <LandingPage
        onNavigate={handleNavigate}
        isAuthenticated={true}
      />
    );
  }

  // Standalone registration and authentication viewable directly via route
  if (currentRoute === '/signup') {
    return (
      <SignupPage
        onNavigate={handleNavigate}
        onSignupSuccess={handleAuthSuccess}
      />
    );
  }

  if (currentRoute === '/login') {
    return (
      <LoginPage
        onNavigate={handleNavigate}
        onLoginSuccess={handleAuthSuccess}
      />
    );
  }
  if (currentRoute === '/forgot-password') {
    return <ForgotPasswordPage onNavigate={handleNavigate} />;
  }
  if (currentRoute === '/reset-password') {
    return <ResetPasswordPage onNavigate={handleNavigate} />;
  }
  if (currentRoute === '/accept-invitation') {
    return (
      <AcceptInvitationPage
        isAuthenticated={true}
        onNavigate={handleNavigate}
        onAccepted={(orgId) => {
          AuthService.setActiveOrgId(orgId);
          setActiveOrgIdState(orgId);
          loadProfile();
        }}
      />
    );
  }

  // Full-screen focused onboarding flow
  if (currentRoute === '/onboarding') {
    return (
      <OnboardingPage
        key={activeBiz?.id || resolvedBizId || 'default'}
        onNavigate={handleNavigate}
        onComplete={() => handleNavigate('/')}
      />
    );
  }

  const renderActivePage = () => {
    const routePath = currentRoute.split('?')[0] || '/';
    switch (routePath) {
      case '/':
        return (
          <OverviewPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/analytics':
        return (
          <AnalyticsPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/investigations':
        return (
          <InvestigationsPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/forecasts':
        return (
          <ForecastsPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/ask':
        return (
          <AskNexusPage
            onNavigate={handleNavigate}
            initialQuery={activeAskQuery}
          />
        );
      case '/data':
        return <DataPage />;
      case '/knowledge':
        return <KnowledgePage />;
      case '/history':
        return <HistoryPage onNavigate={handleNavigate} />;
      case '/connectors':
        return <ConnectorsPage onNavigate={handleNavigate} businessId={activeBiz?.id} />;
      case '/retention':
        return (
          <RetentionPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/pulse':
        return (
          <PulsePage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
          />
        );
      case '/finance':
        return (
          <FinanceBrainPage
            onNavigate={handleNavigate}
            businessId={activeBiz?.id}
            activeRole={currentOrg?.role}
          />
        );
      case '/settings':
        return <SettingsPage onNavigate={handleNavigate} />;
      case '/analyst-studio':
        return <AnalystStudioPage onNavigate={handleNavigate} />;
      case '/business':
        return <BusinessSettingsPage onNavigate={handleNavigate} />;
      default:
        return (
          <OverviewPage
            onNavigate={handleNavigate}
            onAskQuery={handleTriggerAsk}
            businessId={activeBiz?.id}
          />
        );
    }
  };

  return (
    <AppShell
      currentRoute={currentRoute}
      onNavigate={handleNavigate}
      health={health}
      onAskQuery={handleTriggerAsk}
      activeBusinessName={activeBusinessName}
      userRole={userRole}
      onLogout={handleLogout}
      businesses={currentOrg?.businesses || []}
      activeBusinessId={activeBiz?.id}
      onSwitchBusiness={handleSwitchBusiness}
      organizations={userProfile?.tenants || []}
      activeOrganizationId={currentOrg?.organization_id}
      onSwitchOrganization={handleSwitchOrganization}
    >
      <ErrorBoundary key={activeBiz?.id || resolvedBizId || 'default'} fallbackTitle="NEXUS Workspace Diagnostic">
        {renderActivePage()}
      </ErrorBoundary>
    </AppShell>
  );
};

export default App;
