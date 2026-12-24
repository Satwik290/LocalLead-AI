import { useId } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

type Props = React.ComponentProps<"input"> & { label: string; area?: boolean };

export function Field({ label, area, ...props }: Props) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {area ? (
        <Textarea id={id} {...(props as React.ComponentProps<"textarea">)} />
      ) : (
        <Input id={id} {...props} />
      )}
    </div>
  );
}

export function Choice({
  label,
  children,
  ...props
}: React.ComponentProps<"select"> & { label: string }) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} className="h-9 rounded-md border bg-background px-2 text-sm" {...props}>
        {children}
      </select>
    </div>
  );
}

export function Problem({ message }: { message: string }) {
  return message ? (
    <p role="alert" className="text-sm text-destructive">
      {message}
    </p>
  ) : null;
}
