/**
 * Lets non-React code (the axios interceptors) navigate with the app's router.
 * `AuthNavigationBridge` registers the router's navigate function on mount.
 */
export const SIGN_IN_PATH = "/sign-in";
export const NOT_AUTHORIZED_PATH = "/not-authorized";

type Navigate = (path: string) => void;

let navigate: Navigate = (path) => window.location.assign(path);

export function setNavigator(next: Navigate): () => void {
  const previous = navigate;
  navigate = next;
  return () => {
    navigate = previous;
  };
}

export function navigateTo(path: string): void {
  navigate(path);
}
