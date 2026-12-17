import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  mockGetExaminerReview,
  mockSaveExaminerReview,
} from '../api/mockService'
import type { ExaminerReviewUpdate } from '../types/examinerReview'

export const examinerReviewQueryKeys = {
  detail: (claimId: string) =>
    ['claims', claimId, 'examiner-review'] as const,
}

export function useExaminerReview(claimId: string | undefined) {
  return useQuery({
    queryKey: examinerReviewQueryKeys.detail(claimId ?? ''),
    queryFn: () => mockGetExaminerReview(claimId!),
    enabled: Boolean(claimId),
  })
}

export function useSaveExaminerReview(claimId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (update: ExaminerReviewUpdate) =>
      mockSaveExaminerReview(claimId, update),
    onSuccess: (review) => {
      queryClient.setQueryData(
        examinerReviewQueryKeys.detail(claimId),
        review,
      )
    },
  })
}
