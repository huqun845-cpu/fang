import type {Metadata} from 'next';
import {ViewingDesk} from '@/components/viewing/viewing-desk';

export const metadata: Metadata = {title: '看房指挥台 · 马来西亚找房助手'};

export default function ViewingPage() {
  return <ViewingDesk/>;
}
