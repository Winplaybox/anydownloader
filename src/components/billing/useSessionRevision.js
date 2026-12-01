import { useEffect, useState } from 'react';

export default function useSessionRevision() {
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const update = () => setRevision(value => value + 1);
    const storage = event => {
      if (event.key === 'wpb_token' || event.key === 'wpb_session_data' || event.key === null) update();
    };
    window.addEventListener('session-updated', update);
    window.addEventListener('storage', storage);
    return () => {
      window.removeEventListener('session-updated', update);
      window.removeEventListener('storage', storage);
    };
  }, []);
  return revision;
}
