import { Check, Clipboard } from "lucide-react";
import { useState } from "react";
import { toast } from "./toast";

export function CopyButton({
  value,
  label = "Copy",
  copiedLabel = "Copied",
  className = "button button-secondary button-small",
  disabled = false,
}: {
  value: string;
  label?: string;
  copiedLabel?: string;
  className?: string;
  disabled?: boolean;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("clipboard unavailable");
      }
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success("Copied to clipboard");
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      toast.error("Clipboard access was blocked by the browser");
    }
  }

  return (
    <button
      className={className}
      type="button"
      onClick={() => void copy()}
      disabled={disabled || !value}
    >
      {copied ? <Check size={14} aria-hidden="true" /> : <Clipboard size={14} aria-hidden="true" />}
      <span className="copy-label">{copied ? copiedLabel : label}</span>
    </button>
  );
}
