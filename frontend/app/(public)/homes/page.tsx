import {redirect} from 'next/navigation';

// Old address for the long-term listings; they now live on the viewing desk.
export default function HomesPage() {
  redirect('/viewing');
}
