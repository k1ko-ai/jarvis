import { MutationCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./client";

/**
 * The backend runs on this machine, so the browser's online/offline state says nothing about
 * whether it can be reached. React Query's default networkMode ("online") pauses every request
 * while the browser reports no internet; with "always" a send, a refetch or an error still shows
 * when Wi-Fi is off (R2-14).
 */
export function createQueryClient(): QueryClient {
  // Every change writes an audit entry; refresh the activity views after any mutation.
  const mutationCache = new MutationCache({
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["audit"] }),
  });
  const queryClient: QueryClient = new QueryClient({
    defaultOptions: {
      queries: {
        networkMode: "always",
        staleTime: 10_000,
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
      },
      mutations: { networkMode: "always" },
    },
    mutationCache,
  });
  return queryClient;
}
