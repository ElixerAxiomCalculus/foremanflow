import { Link } from "react-router";
import { Button } from "@/components/ui/Button";

export default function NotFound() {
  return (
    <main className="grid min-h-dvh content-center justify-items-center gap-8 px-5 text-center">
      <h1 className="title text-[clamp(72px,16vw,200px)]">Off the paper</h1>
      <p className="text-lg text-muted">Nothing is drawn at this address.</p>
      <Button asChild>
        <Link to="/">Back to the start</Link>
      </Button>
    </main>
  );
}
