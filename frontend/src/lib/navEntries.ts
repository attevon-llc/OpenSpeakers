import type { RouteId } from '$app/types';
import type { IconName } from './components/ui/iconRegistry';

export interface NavGroup {
  label: string;
  items: { href: RouteId; label: string; icon: IconName }[];
}

export const NAV: NavGroup[] = [
  {
    label: 'Create',
    items: [
      { href: '/clone', label: 'Voices', icon: 'mic' },
      { href: '/tts', label: 'Speech', icon: 'audio-lines' },
      { href: '/batch', label: 'Batch', icon: 'list' },
      { href: '/compare', label: 'Compare', icon: 'columns-2' },
      { href: '/convert', label: 'Change voice', icon: 'refresh-cw' },
      { href: '/transcribe', label: 'Transcribe', icon: 'file-text' },
    ],
  },
  {
    label: 'Library',
    items: [{ href: '/history', label: 'History', icon: 'history' }],
  },
  {
    label: 'System',
    items: [
      { href: '/models', label: 'Models', icon: 'cpu' },
      { href: '/settings', label: 'Settings', icon: 'settings' },
    ],
  },
];
