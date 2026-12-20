import { type RefObject, useEffect, useRef } from "react";

/**
 * Whether the component is still mounted, read after an await that may end
 * once it has closed. Set again on mount: StrictMode runs the cleanup once
 * before the component is used, and a ref left false then would leave a
 * failed save saying nothing.
 */
export function useMountedRef(): RefObject<boolean> {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  return mounted;
}
