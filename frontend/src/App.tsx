import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { DemoAuthProvider } from './context/DemoAuthContext';
import { LanguageProvider } from './context/LanguageContext';
import EduPassBackdrop from './components/visual/EduPassBackdrop';
import AppRoutes from './routes/AppRoutes';

export default function App(): React.ReactElement {
  return (
    <LanguageProvider>
      <AuthProvider>
        <DemoAuthProvider>
          <EduPassBackdrop />
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </DemoAuthProvider>
      </AuthProvider>
    </LanguageProvider>
  );
}
