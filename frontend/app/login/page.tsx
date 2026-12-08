import type {Metadata} from 'next';
import {Suspense} from 'react';
import {LoginForm} from '@/components/auth/login-form';

export const metadata: Metadata = {title: '登录 · 马来西亚找房助手'};

export default function LoginPage() {
  return <Suspense><LoginForm/></Suspense>;
}
