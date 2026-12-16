import { Copy } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";

/** A patient's sign-in ID and temporary password, shown once to the clinician. */
export function LoginDetails({ code, password }: { code: string; password: string }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`Patient ID: ${code}\nTemporary password: ${password}`);
      toast.success("Sign-in details copied");
    } catch {
      toast.error("Copy is not available. Please write the details down.");
    }
  };
  return (
    <div className="rounded-2xl border border-border bg-card p-5" aria-live="polite">
      <dl className="grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-sm font-medium text-muted-foreground">Patient ID</dt>
          <dd className="tabular mt-0.5 text-2xl font-bold tracking-wider text-heading">{code}</dd>
        </div>
        <div>
          <dt className="text-sm font-medium text-muted-foreground">Temporary password</dt>
          <dd className="tabular mt-0.5 text-2xl font-bold tracking-wide text-heading">
            {password}
          </dd>
        </div>
      </dl>
      <p className="mt-3 text-sm text-muted-foreground">
        Give these to the patient. The password is shown only now; if it is lost, use “Reset
        sign-in” on the patient’s page to make a new one.
      </p>
      <Button variant="outline" className="mt-3" onClick={() => void copy()}>
        <Copy />
        Copy sign-in details
      </Button>
    </div>
  );
}
