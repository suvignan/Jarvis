/**
 * Runtime action selectors for stable identity across rerenders.
 * 
 * Zustand selectors must have stable identity to work correctly
 * with React effect dependencies. These selector hooks extract the
 * action creators at module scope so they maintain stable identity.
 */

import { useRuntimeStore } from '../state/useRuntimeStore.js';
import type { RuntimeStore } from '../state/useRuntimeStore.js';

/**
 * Get the connect action (stable identity).
 * Allows effects to depend on it without triggering constantly.
 */
export const useConnect = () => useRuntimeStore((state: RuntimeStore) => state.connect);

/**
 * Get the disconnect action (stable identity).
 */
export const useDisconnect = () => useRuntimeStore((state: RuntimeStore) => state.disconnect);

/**
 * Get the refreshHealth action (stable identity).
 */
export const useRefreshHealth = () => useRuntimeStore((state: RuntimeStore) => state.refreshHealth);

/**
 * Get the clearConversation action (stable identity).
 */
export const useClearConversation = () => useRuntimeStore((state: RuntimeStore) => state.clearConversation);
