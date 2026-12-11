/*
 * A spec field as the start screen and the Studio's Outline show it, laid out like affectUI's Form Field: a real
 * label above the control (with the field's state as a Badge, and Accept while it's proposed), the right affectUI
 * control for its type, and one line under it for the hint, which an error replaces.
 */
import { useId } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { TagInput } from "@/components/ui/tag-input";
import { TextArea } from "@/components/ui/text-area";
import { TextField } from "@/components/ui/text-field";
import { Icon } from "@/components/studio/Icon";
import type { BusinessArea, IntakeField, IntakeValue, SubjectArea } from "@/data/taxonomy";
import { PlusIcon } from "@/lib/icons";
import type { FieldStatus } from "@/lib/intake";

export const STATUS: Record<FieldStatus, { tone: "warning" | "purple" | "neutral" | "success"; label: string } | null> = {
  needed: { tone: "warning", label: "needed" },
  proposed: { tone: "purple", label: "proposed" },
  default: { tone: "neutral", label: "default" },
  set: { tone: "success", label: "set" },
  empty: null,
};

/** One-click additions for a tags field: the subject areas' KPIs for KPIs (all of the business area's while none is
 *  picked), else the field's own suggestions – minus what's already in */
function suggestionsFor(field: IntakeField, tags: string[], area: BusinessArea | null, subjects?: SubjectArea[]) {
  const pool =
    field.key === "kpis"
      ? (subjects?.length ? subjects : (area?.subjectAreas ?? [])).flatMap((s) => s.kpis)
      : (field.suggestions ?? []);
  return [...new Set(pool)].filter((k) => !tags.includes(k));
}

/** `compact`: the Outline's narrow column – a text field grows to show its whole value instead of cutting it off */
export function FieldControl({ field, value, onChange, area, subjects, compact, id, error }: {
  field: IntakeField;
  value: IntakeValue;
  onChange: (v: IntakeValue) => void;
  area: BusinessArea | null;
  subjects?: SubjectArea[];
  compact?: boolean;
  /** The control's id, for the label above it; without one the control names itself */
  id?: string;
  error?: string;
}) {
  const label = field.label;
  const named = id ? { id } : { "aria-label": label };
  const hint = field.hint;
  if (field.type === "select")
    return <Select {...named} size="sm" options={(field.options ?? []).map((o) => ({ value: o, label: o }))} value={typeof value === "string" && value ? value : null} onChange={(v) => onChange(v)} placeholder="Choose…" hint={hint} error={error} />;
  if (field.type === "tags") {
    const tags = Array.isArray(value) ? value : [];
    const more = suggestionsFor(field, tags, area, subjects);
    return (
      <div className="onb-field__tags">
        <TagInput {...named} value={tags} onChange={onChange} placeholder={field.placeholder ?? "Type and press Enter"} hint={hint} error={error} />
        {more.length > 0 && (
          <div className="onb-field__suggest" role="group" aria-label={field.key === "kpis" ? "KPIs from the registry" : `More for ${label}`}>
            <span className="onb-field__suggest-label">{field.key === "kpis" ? "From the registry" : (field.suggestLabel ?? "Add")}</span>
            {more.slice(0, 6).map((k) => (
              <button key={k} type="button" className="onb-field__chip" aria-label={`Add ${k}`} onClick={() => onChange([...tags, k])}>
                <Icon icon={PlusIcon} size={12} />
                {k}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }
  if (field.type === "textarea" || (compact && field.type === "text"))
    return <TextArea {...named} placeholder={field.placeholder} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)} minRows={field.type === "textarea" ? 2 : 1} maxRows={5} hint={hint} error={error} />;
  return <TextField {...named} size="sm" placeholder={field.placeholder} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)} hint={hint} error={error} />;
}

/** A field's head: its label, its state as a Badge, and Accept while it's proposed. Accept keeps its full width;
 *  a long label wraps instead */
export function FieldHead({ label, status, onAccept, htmlFor }: { label: string; status: FieldStatus; onAccept?: () => void; htmlFor?: string }) {
  const badge = STATUS[status];
  return (
    <div className="onb-field__head">
      {htmlFor ? (
        <label className="onb-row__title onb-field__label" htmlFor={htmlFor}>
          {label}
        </label>
      ) : (
        <span className="onb-row__title onb-field__label">{label}</span>
      )}
      {badge && <Badge tone={badge.tone}>{badge.label}</Badge>}
      {status === "proposed" && onAccept && (
        <Button variant="ghost" size="sm" className="onb-field__accept" onClick={onAccept}>
          Accept
        </Button>
      )}
    </div>
  );
}

/** One field: its labelled head, then the control with its hint (or error) under it */
export function SpecField({ field, status, value, area, subjects, compact, error, onChange, onAccept }: {
  field: IntakeField;
  status: FieldStatus;
  value: IntakeValue;
  area: BusinessArea | null;
  subjects?: SubjectArea[];
  compact?: boolean;
  error?: string;
  onChange: (v: IntakeValue) => void;
  onAccept: () => void;
}) {
  const id = `${useId()}-${field.key}`;
  return (
    <div className="onb-field" data-field={field.key}>
      <FieldHead label={field.label} status={status} onAccept={onAccept} htmlFor={id} />
      <FieldControl field={field} area={area} subjects={subjects} compact={compact} value={value} onChange={onChange} id={id} error={error} />
    </div>
  );
}
