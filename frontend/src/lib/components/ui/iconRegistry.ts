/** Lucide icons (ISC), one deep import each so the bundle holds only these. */
import type { LucideIcon } from '@lucide/svelte';
import ArrowDown from '@lucide/svelte/icons/arrow-down';
import ArrowUp from '@lucide/svelte/icons/arrow-up';
import AudioLines from '@lucide/svelte/icons/audio-lines';
import Columns2 from '@lucide/svelte/icons/columns-2';
import Copy from '@lucide/svelte/icons/copy';
import Cpu from '@lucide/svelte/icons/cpu';
import Download from '@lucide/svelte/icons/download';
import FileText from '@lucide/svelte/icons/file-text';
import History from '@lucide/svelte/icons/history';
import List from '@lucide/svelte/icons/list';
import LoaderCircle from '@lucide/svelte/icons/loader-circle';
import MessagesSquare from '@lucide/svelte/icons/messages-square';
import Mic from '@lucide/svelte/icons/mic';
import Pause from '@lucide/svelte/icons/pause';
import PenLine from '@lucide/svelte/icons/pen-line';
import Play from '@lucide/svelte/icons/play';
import Plus from '@lucide/svelte/icons/plus';
import RefreshCw from '@lucide/svelte/icons/refresh-cw';
import Settings from '@lucide/svelte/icons/settings';
import Square from '@lucide/svelte/icons/square';
import SquareDashed from '@lucide/svelte/icons/square-dashed';
import Trash2 from '@lucide/svelte/icons/trash-2';
import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
import Upload from '@lucide/svelte/icons/upload';
import WandSparkles from '@lucide/svelte/icons/wand-sparkles';
import X from '@lucide/svelte/icons/x';

export const ICONS = {
  'arrow-down': ArrowDown,
  'arrow-up': ArrowUp,
  'audio-lines': AudioLines,
  'columns-2': Columns2,
  copy: Copy,
  cpu: Cpu,
  download: Download,
  'file-text': FileText,
  history: History,
  list: List,
  'loader-circle': LoaderCircle,
  'messages-square': MessagesSquare,
  mic: Mic,
  pause: Pause,
  'pen-line': PenLine,
  play: Play,
  plus: Plus,
  'refresh-cw': RefreshCw,
  settings: Settings,
  square: Square,
  'square-dashed': SquareDashed,
  'trash-2': Trash2,
  'triangle-alert': TriangleAlert,
  upload: Upload,
  'wand-sparkles': WandSparkles,
  x: X,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;
