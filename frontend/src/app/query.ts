import { QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, error) => {
        if (error instanceof Error && "status" in error) {
          const status = Number(error.status);
          if (status >= 400 && status < 500) return false;
        }
        return count < 2;
      },
      refetchOnWindowFocus: false,
    },
  },
});
