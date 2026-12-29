import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { DemoAuthProvider } from './context/DemoAuthContext';
import AppRoutes from './routes/AppRoutes';

export default function App(): React.ReactElement {
  return (
    <AuthProvider>
      <DemoAuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </DemoAuthProvider>
    </AuthProvider>
  );
}
