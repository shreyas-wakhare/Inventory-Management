/**
 * Lightweight client-side cross-view invalidation & window-focus refresh helpers
 * so mutations in Products, Asset Units, Accessory Stock, DO, or CO keep all views in sync.
 */

export type InventoryDomain =
  | "products"
  | "asset-units"
  | "accessory-stock"
  | "do"
  | "co";

const EVENT_NAME = "ser-inventory:changed";

export function emitInventoryChanged(domains: InventoryDomain[]): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<InventoryDomain[]>(EVENT_NAME, { detail: domains }));
}

export function subscribeInventoryChanged(
  targetDomain: InventoryDomain | readonly InventoryDomain[],
  onChange: () => void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const targets = Array.isArray(targetDomain) ? targetDomain : [targetDomain];
  const listener = (event: Event) => {
    const custom = event as CustomEvent<InventoryDomain[]>;
    if (!Array.isArray(custom.detail) || custom.detail.some((d) => targets.includes(d))) {
      onChange();
    }
  };
  window.addEventListener(EVENT_NAME, listener);
  return () => window.removeEventListener(EVENT_NAME, listener);
}

export function subscribeWindowFocus(onFocus: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handleFocus = () => onFocus();
  const handleVisibility = () => {
    if (document.visibilityState === "visible") {
      onFocus();
    }
  };
  window.addEventListener("focus", handleFocus);
  document.addEventListener("visibilitychange", handleVisibility);
  return () => {
    window.removeEventListener("focus", handleFocus);
    document.removeEventListener("visibilitychange", handleVisibility);
  };
}
