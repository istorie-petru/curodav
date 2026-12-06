/**
 * Pineart's menu API over the main app's shared floating menu (static/ui/menu.js), so callers keep describing a
 * menu as data while the panel, positioning, keyboard and closing rules are the main app's.
 * Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
 */

export interface ActionMenuItem {
  label: string;
  action: string;
  icon?: string;
  danger?: boolean;
  /** Starts a new group (a line) above this item. */
  dividerBefore?: boolean;
  /** Renders a link instead of a button. */
  href?: string;
  /** Icon-only entry; consecutive ones share one row. */
  iconRow?: boolean;
  /** The current choice in a single-select list. */
  selected?: boolean;
}

export interface ActionMenuSection {
  items: ActionMenuItem[];
}

export interface ActionMenuOptions {
  trigger: HTMLElement;
  sections?: ActionMenuSection[];
  onAction?: (action: string) => void;
  ariaLabel?: string;
  /** Fills a panel that is not a list of items (a swatch grid, a checkbox list). */
  renderContent?: (panel: HTMLElement) => void;
  /** Opens the panel at a point (right click, long press) instead of off the trigger. */
  anchor?: { top: number; bottom: number; left: number; right: number };
  align?: "left" | "right";
  matchTriggerWidth?: boolean;
  /** Fires however the menu closes. */
  onClose?: () => void;
}

export function closeActionMenu(): void {
  CCUI.menu.close();
}

/** Opens a menu, closing any other open one first. */
export function openActionMenu(options: ActionMenuOptions): void {
  CCUI.menu.close();
  const entries: (CCUIMenuEntry | null)[] = [];
  (options.sections ?? []).forEach((section, index) => {
    if (index > 0) entries.push(null);
    section.items.forEach((item) => {
      if (item.dividerBefore) entries.push(null);
      entries.push({
        label: item.label,
        icon: item.icon,
        danger: item.danger,
        href: item.href,
        checked: item.selected ? true : undefined,
        iconOnly: Boolean(item.icon && item.iconRow),
        onSelect: () => options.onAction?.(item.action),
      });
    });
  });
  const box = options.anchor;
  CCUI.menu.open({
    anchor: options.trigger,
    point: box ? { x: box.left, y: box.bottom + 4 } : undefined,
    entries,
    render: options.renderContent,
    align: options.align,
    matchWidth: options.matchTriggerWidth,
    ariaLabel: options.ariaLabel,
    onClose: options.onClose,
  });
}

/** Opens the menu, or closes it if it is already open for this trigger. */
export function toggleActionMenu(options: ActionMenuOptions): void {
  if (CCUI.menu.isOpenFor(options.trigger)) CCUI.menu.close();
  else openActionMenu(options);
}

export function isActionMenuOpenFor(trigger: HTMLElement): boolean {
  return CCUI.menu.isOpenFor(trigger);
}
