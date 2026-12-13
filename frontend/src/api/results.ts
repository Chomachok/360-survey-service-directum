import api from './client'

export const getResults = (surveyId: number) =>
  api.get(`/surveys/${surveyId}/results`).then(res => res.data)

export const exportDocx = async (surveyId: number) => {
  const res = await api.get(`/surveys/${surveyId}/results/export/docx`, {
    responseType: 'blob',
  })

  const cd = res.headers['content-disposition'] as string | undefined
  let fileName = `Результаты_опроса_${surveyId}.docx`
  if (cd) {
    const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(cd)
    const ascii = /filename="?([^";]+)"?/i.exec(cd)
    if (utf8) fileName = decodeURIComponent(utf8[1])
    else if (ascii) fileName = ascii[1]
  }

  const blob = new Blob([res.data], {
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}