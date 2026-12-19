'use client'

import { useCallback, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import {
    researchAPI,
    type ResearchBriefDetailResponse,
    type ResearchFeedIndexResponse,
    type ResearchIndexQuery,
} from '@/lib/api/research'
import { buildResearchIndexViewModel } from '@/lib/adapters/research'

export function useResearchIndex(token: string | null, params: ResearchIndexQuery = {}) {
    const queryClient = useQueryClient()
    const [isRefreshing, setIsRefreshing] = useState(false)
    const { session, verdict, limit } = params
    const queryKey = useMemo(
        () => ['research-index', token, session ?? 'all', verdict ?? 'all', limit ?? 'all'] as const,
        [token, session, verdict, limit],
    )

    const query = useQuery<ResearchFeedIndexResponse, Error>({
        queryKey,
        queryFn: () => researchAPI.index(token as string, { session, verdict, limit }),
        enabled: Boolean(token),
        staleTime: 60_000,
        retry: false,
    })

    const refresh = useCallback(async () => {
        if (!token) return
        setIsRefreshing(true)
        try {
            const fresh = await researchAPI.index(token, { session, verdict, limit, refresh: true })
            queryClient.setQueryData(queryKey, fresh)
        } catch {
            await query.refetch()
        } finally {
            setIsRefreshing(false)
        }
    }, [limit, query, queryClient, queryKey, session, token, verdict])

    return {
        index: query.data ? buildResearchIndexViewModel(query.data) : null,
        isLoading: query.isLoading,
        isRefreshing,
        error: query.error ? query.error.message : null,
        refresh,
    }
}

export function useResearchBrief(briefId: string | null, token: string | null) {
    const queryClient = useQueryClient()
    const [isRefreshing, setIsRefreshing] = useState(false)
    const queryKey = useMemo(() => ['research-brief', token, briefId] as const, [token, briefId])

    const query = useQuery<ResearchBriefDetailResponse, Error>({
        queryKey,
        queryFn: () => researchAPI.brief(briefId as string, token as string),
        enabled: Boolean(token && briefId),
        staleTime: 60_000,
        retry: false,
    })

    const refresh = useCallback(async () => {
        if (!token || !briefId) return
        setIsRefreshing(true)
        try {
            const fresh = await researchAPI.brief(briefId, token, { refresh: true })
            queryClient.setQueryData(queryKey, fresh)
        } catch {
            await query.refetch()
        } finally {
            setIsRefreshing(false)
        }
    }, [briefId, query, queryClient, queryKey, token])

    return {
        brief: query.data ?? null,
        isLoading: query.isLoading,
        isRefreshing,
        error: query.error ? query.error.message : null,
        refresh,
    }
}
