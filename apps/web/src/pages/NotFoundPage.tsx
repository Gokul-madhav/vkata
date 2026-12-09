import { LinkButton } from "../components/ui/Button";
import { EmptyState } from "../components/ui/Page";

export function NotFoundPage() {
  return (
    <section className="py-16">
      <h1 className="sr-only">Page not found</h1>
      <EmptyState
        icon="search"
        title="Page not found"
        action={
          <>
            <LinkButton to="/" variant="primary">
              Go home
            </LinkButton>
            <LinkButton to="/status">Go to system status</LinkButton>
          </>
        }
      >
        This page doesn't exist yet.
      </EmptyState>
    </section>
  );
}
