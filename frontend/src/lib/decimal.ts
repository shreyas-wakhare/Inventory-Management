/**
 * Exact fixed-scale (3 decimal places) decimal arithmetic helpers using BigInt
 * milli-units to avoid IEEE-754 floating-point rounding drift on stock quantities.
 */

const DECIMAL_RE = /^(-)?(\d+)(?:\.(\d+))?$/;

/**
 * Parse a decimal string (e.g. "12.5", "1627.000", "0") into integer milli-units (scale = 3).
 * Returns null if the input is not a valid decimal with at most 3 fractional digits.
 */
export function parseDecimalToMilli(raw: string): bigint | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  const match = DECIMAL_RE.exec(trimmed);
  if (!match) return null;

  const [, sign, wholePart, fracPart = ""] = match;
  if (fracPart.length > 3) return null;

  const paddedFrac = fracPart.padEnd(3, "0");
  const magnitude = BigInt(wholePart) * 1000n + BigInt(paddedFrac);
  return sign ? -magnitude : magnitude;
}

/**
 * Format integer milli-units into a canonical 3-decimal API string (e.g. "12.500").
 */
export function formatMilliToDecimal(milli: bigint): string {
  const negative = milli < 0n;
  const abs = negative ? -milli : milli;
  const whole = abs / 1000n;
  const frac = (abs % 1000n).toString().padStart(3, "0");
  return `${negative ? "-" : ""}${whole.toString()}.${frac}`;
}

/**
 * Normalize a valid decimal string into canonical 3-decimal precision ("10" -> "10.000").
 */
export function normalizeDecimalString(raw: string): string | null {
  const milli = parseDecimalToMilli(raw);
  return milli === null ? null : formatMilliToDecimal(milli);
}

/**
 * Format a decimal string for UI display with thousands separators, trimming trailing
 * ".000" when whole while preserving exact fractional precision without float conversion.
 */
export function formatDisplayQty(raw: string | number | null | undefined): string {
  if (raw === null || raw === undefined) return "0";
  const text = String(raw).trim();
  const milli = parseDecimalToMilli(text);
  if (milli === null) return text || "0";

  const negative = milli < 0n;
  const abs = negative ? -milli : milli;
  const wholeStr = (abs / 1000n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fracNum = abs % 1000n;

  if (fracNum === 0n) {
    return `${negative ? "-" : ""}${wholeStr}`;
  }
  const fracStr = fracNum.toString().padStart(3, "0").replace(/0+$/, "");
  return `${negative ? "-" : ""}${wholeStr}.${fracStr}`;
}

export interface BalanceComputationResult {
  valid: boolean;
  totalQty?: string;
  outPassQty?: string;
  remainingQty?: string;
  error?: string;
}

/**
 * Compute and validate exact remaining_qty = total_qty - out_pass_qty.
 */
export function computeAccessoryBalance(
  totalRaw: string,
  outPassRaw: string,
): BalanceComputationResult {
  const totalMilli = parseDecimalToMilli(totalRaw);
  if (totalMilli === null) {
    return {
      valid: false,
      error: "Total Qty must be a valid number with up to 3 decimal places.",
    };
  }
  const outPassMilli = parseDecimalToMilli(outPassRaw);
  if (outPassMilli === null) {
    return {
      valid: false,
      error: "Out Pass Qty must be a valid number with up to 3 decimal places.",
    };
  }
  if (totalMilli < 0n) {
    return { valid: false, error: "Total Qty cannot be negative." };
  }
  if (outPassMilli < 0n) {
    return { valid: false, error: "Out Pass Qty cannot be negative." };
  }
  if (outPassMilli > totalMilli) {
    return { valid: false, error: "Out Pass Qty cannot exceed Total Qty." };
  }

  const remainingMilli = totalMilli - outPassMilli;
  return {
    valid: true,
    totalQty: formatMilliToDecimal(totalMilli),
    outPassQty: formatMilliToDecimal(outPassMilli),
    remainingQty: formatMilliToDecimal(remainingMilli),
  };
}
