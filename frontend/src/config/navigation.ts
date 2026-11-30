export interface NavItem {
  label: string;
  href: string;
  domain: string;
  description: string;
}

export const DASHBOARD_NAV_ITEMS: readonly NavItem[] = [
  {
    label: "Overview",
    href: "/",
    domain: "overview",
    description: "Live KPIs & health",
  },
  {
    label: "Products Catalog",
    href: "/products",
    domain: "products",
    description: "Assets & Accessories SKUs",
  },
  {
    label: "Asset Units",
    href: "/asset-units",
    domain: "asset-units",
    description: "Serialized physical units",
  },
  {
    label: "Accessory Stock",
    href: "/accessory-stock",
    domain: "accessory-stock",
    description: "Collection-scoped balances",
  },
  {
    label: "DO",
    href: "/do",
    domain: "do",
    description: "Delivery Orders (Outbound)",
  },
  {
    label: "CO",
    href: "/co",
    domain: "co",
    description: "Collection Orders (Inbound)",
  },
] as const;
