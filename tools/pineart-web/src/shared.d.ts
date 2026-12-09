// The main app's shared web tools (webapp/src/static/ui/*.js, toast.js), loaded as globals before pineart.js.
interface CCUIMenuEntry {
  label: string;
  icon?: string;
  checked?: boolean;
  danger?: boolean;
  href?: string;
  hidden?: boolean;
  iconOnly?: boolean;
  onSelect?: () => void;
}
interface CCUIMenuOptions {
  anchor?: HTMLElement;
  point?: { x: number; y: number };
  entries?: (CCUIMenuEntry | null)[];
  render?: (panel: HTMLElement) => void;
  align?: "left" | "right";
  matchWidth?: boolean;
  ariaLabel?: string;
  className?: string;
  onClose?: () => void;
}
interface CCUIModalOptions {
  title?: string;
  header?: boolean;
  className?: string;
  bodyClass?: string;
  maxWidth?: string;
  bare?: boolean;
  onClose?: () => void;
}
interface CCUIModalHandle {
  overlay: HTMLElement;
  dialog: HTMLElement;
  header: HTMLElement | null;
  body: HTMLElement | null;
  footer: HTMLElement | null;
  close: () => void;
}
declare const CCUI: {
  dropped(transfer: DataTransfer, wanted: (file: File) => boolean): Promise<{ files: File[]; skipped: number }>;
  icon(name: string): SVGElement;
  emptyState(text: string): HTMLElement;
  modal: { open(options: CCUIModalOptions): CCUIModalHandle };
  toast(message: string, options?: Record<string, unknown>): { dismiss(): void; set(options: Record<string, unknown>): boolean };
  confirm(message: string, options?: { confirmLabel?: string }): Promise<boolean>;
  menu: { open(options: CCUIMenuOptions): { close(): void; panel: HTMLElement | null }; close(): void; isOpen(): boolean; isOpenFor(anchor: HTMLElement): boolean };
};
