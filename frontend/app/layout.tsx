import type {Metadata} from 'next';import './globals.css';import {Providers} from '@/components/providers';
export const metadata:Metadata={title:'马来西亚找房助手',description:'长租、买房、日租房源自动汇总，一句话找房'};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="zh-CN"><body><Providers>{children}</Providers></body></html>}
