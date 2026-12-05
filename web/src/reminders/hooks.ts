import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useApi } from '../api/client'
import { useAuth } from '../auth/AuthProvider'
import type { Reminder, ReminderDigest, ReminderList } from '../api/types'
import { withViewTransition } from '../lib/viewTransition'

const listKey = ['reminders', 'list'] as const
const countKey = ['reminders', 'count'] as const
export function useReminders() {
  const api = useApi(); const { status } = useAuth()
  return useQuery({ queryKey: listKey, queryFn: () => api<ReminderList>('/api/v1/reminders'), enabled: status === 'signedIn' })
}
export function useReminderCount() {
  const api = useApi(); const { status } = useAuth()
  return useQuery({ queryKey: countKey, queryFn: () => api<{ open: number }>('/api/v1/reminders/count'), enabled: status === 'signedIn', refetchInterval: 60_000 })
}
export function useReminderDigest() {
  const api = useApi(); const { status } = useAuth()
  return useQuery({ queryKey: ['reminders', 'digest'], queryFn: () => api<ReminderDigest | null>('/api/v1/reminders/digest'), enabled: status === 'signedIn' })
}
function useReminderAction(action: 'done' | 'snooze') {
  const api = useApi(); const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, days }: { id: string; days?: 1 | 3 | 7 }) => api<Reminder>(`/api/v1/reminders/${id}/${action}`, { method: 'POST', ...(action === 'snooze' ? { body: { days } } : {}) }),
    onMutate: async ({ id }) => {
      await client.cancelQueries({ queryKey: listKey })
      const previous = client.getQueryData<ReminderList>(listKey)
      const removed = previous?.items.find(item => item.id === id)
      withViewTransition(() => client.setQueryData<ReminderList>(listKey, current => current && ({ ...current, items: current.items.filter(item => item.id !== id) })))
      return { removed }
    },
    onError: (_error, _variables, context) => {
      const removed = context?.removed
      if (removed) withViewTransition(() => client.setQueryData<ReminderList>(listKey, current => current && ({ ...current, items: current.items.some(item => item.id === removed.id) ? current.items : [...current.items, removed].sort((a, b) => a.due_on.localeCompare(b.due_on)) })))
    },
    onSettled: () => {
      // Wait for other optimistic writes before fetching the server's list.
      if (client.isMutating({ mutationKey: ['reminders', 'write'] }) === 1) {
        return Promise.all([client.invalidateQueries({ queryKey: listKey }), client.invalidateQueries({ queryKey: countKey })])
      }
    },
    mutationKey: ['reminders', 'write'],
  })
}
export function useMarkDone() { return useReminderAction('done') }
export function useSnooze() { return useReminderAction('snooze') }
