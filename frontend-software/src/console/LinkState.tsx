import { useQuery } from "@tanstack/react-query";
import { useSession } from "@/api/session";
import { transport } from "@/api/transport";
import { health } from "@/api/queries";
import { Trouble } from "@/components/ui/States";

/** One line when the service answers, and help when it does not. */
export function LinkState() {
  const { data, error, refetch } = useQuery(health);
  const base = useSession((s) => s.base);
  if (transport().mode === "recorded") return <p className="text-muted">A recorded run. Nothing you do is sent anywhere.</p>;
  if (error) return <Trouble error={error} onRetry={() => void refetch()} />;
  if (!data) return <p className="text-muted">Asking the service at {base}</p>;
  return <p className="text-muted">Connected to the service on this computer</p>;
}
