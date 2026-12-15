import { useParams, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getSurvey } from '../api/surveys'
import { getSurveyQuestions } from '../api/questions'
import { ArrowLeft, Eye } from 'lucide-react'
import { QuestionType } from '../types'
import LogoLoader from '../components/LogoLoader'

export default function SurveyPreview() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const surveyId = parseInt(id!)

  const { data: survey, isLoading: surveyLoading } = useQuery({
    queryKey: ['survey', surveyId],
    queryFn: () => getSurvey(surveyId),
    enabled: !!surveyId,
  })

  const { data: questions, isLoading: qLoading } = useQuery({
    queryKey: ['questions', surveyId],
    queryFn: () => getSurveyQuestions(surveyId),
    enabled: !!surveyId,
  })

  if (surveyLoading || qLoading) return <LogoLoader />

  if (!survey) {
    return (
      <div className="card max-w-3xl mx-auto mt-8 text-center py-12">
        <p className="text-gray-500">Опрос не найден</p>
        <button onClick={() => navigate('/')} className="btn-primary mt-4">
          Назад к дашборду
        </button>
      </div>
    )
  }

  const sortedQuestions = [...(questions || [])].sort((a, b) => a.order - b.order)

  return (
    <div className="max-w-3xl mx-auto">
      <button
        onClick={() => navigate(`/survey/${surveyId}/questions`)}
        className="flex items-center text-gray-500 hover:text-directum-dark mb-6 transition-colors animate-fadeInUp"
      >
        <ArrowLeft size={20} className="mr-2" />
        Назад к редактированию
      </button>

      <div className="flex items-center gap-2 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-3 mb-4 text-sm text-blue-700 dark:text-blue-300 animate-fadeInUp">
        <Eye size={16} />
        <span>
          Режим предпросмотра. Ответы не сохраняются - так опрос увидят респонденты.
        </span>
      </div>

      <div className="card animate-fadeInUp">
        <h1 className="text-2xl font-bold text-directum-dark mb-2">{survey.title}</h1>
        {survey.description && (
          <p className="text-gray-500 mb-2">{survey.description}</p>
        )}

        <div className="mt-8 space-y-6">
          {sortedQuestions.length === 0 ? (
            <p className="text-gray-500 text-center py-8">
              В опросе пока нет вопросов
            </p>
          ) : (
            sortedQuestions.map((q, index) => (
              <div
                key={q.id}
                className="pb-6 border-b border-gray-100 dark:border-gray-800 last:border-0 last:pb-0"
              >
                <div className="flex items-start gap-2 mb-3">
                  <span className="text-sm font-medium text-gray-400 min-w-[24px] mt-0.5">
                    {index + 1}.
                  </span>
                  <p className="flex-1 font-medium text-directum-dark break-words">
                    {q.text}
                    {q.required && <span className="text-red-500 ml-1">*</span>}
                  </p>
                </div>

                <div className="ml-8">
                  {q.type === QuestionType.Text ? (
                    <textarea
                      disabled
                      placeholder="Ответ респондента"
                      rows={3}
                      className="input-field resize-none opacity-60 cursor-not-allowed"
                    />
                  ) : (
                    <div className="space-y-2">
                      {q.options?.map((option: string, optIdx: number) => (
                        <label
                          key={optIdx}
                          className="flex items-center gap-2 opacity-60 cursor-not-allowed"
                        >
                          <input
                            type="radio"
                            disabled
                            name={`preview-q-${q.id}`}
                            className="w-4 h-4 text-directum-orange border-gray-300"
                          />
                          <span className="text-sm text-gray-700 dark:text-gray-300">
                            {option}
                          </span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        {sortedQuestions.length > 0 && (
          <div className="mt-8 pt-6 border-t border-gray-200 dark:border-gray-700">
            <button
              disabled
              title="Недоступно в режиме предпросмотра"
              className="btn-primary w-full opacity-50 cursor-not-allowed"
            >
              Отправить ответы
            </button>
            <p className="text-xs text-gray-400 text-center mt-2">
              Кнопка неактивна — это предпросмотр
            </p>
          </div>
        )}
      </div>
    </div>
  )
}