import {AlertCircle} from 'lucide-react';import {Card} from '@/components/ui/primitives';
export function ConnectionState({resource='后端接口'}:{resource?:string}){return <Card className="connection"><AlertCircle size={18}/><div><b>正在等待{resource}</b><p>请连接后端并配置 API_BASE_URL。服务可用后这里会显示真实数据，不会把示例数据当成真实数据展示。</p></div></Card>}
