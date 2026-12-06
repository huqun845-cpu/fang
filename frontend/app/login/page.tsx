import type {Metadata} from 'next';
import {Suspense} from 'react';
import {LoginForm} from '@/components/auth/login-form';

export const metadata: Metadata = {title: '登录 · KL Stay Finder'};

export default function LoginPage() {
  return <Suspense><LoginForm/></Suspense>;
}
