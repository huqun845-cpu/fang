import {redirect} from 'next/navigation';

// Short stays only for now: the viewing desk (components/viewing) is kept but not shown.
export default function ViewingPage() {
  redirect('/stays');
}
