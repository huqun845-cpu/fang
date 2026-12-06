import {redirect} from 'next/navigation';

// The ask box now lives at the top of the viewing desk.
export default function AskPage() {
  redirect('/viewing');
}
