import axios from 'axios'

export const api = axios.create({ baseURL: '/api' })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('qiming_admin_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

export function downloadUrl(path) {
  return api.get(path, { responseType: 'blob' }).then((response) => {
    const disposition = response.headers['content-disposition'] || ''
    const match = disposition.match(/filename="?([^";]+)"?/)
    const anchor = document.createElement('a')
    anchor.href = URL.createObjectURL(response.data)
    anchor.download = match?.[1] || 'download'
    anchor.click()
    URL.revokeObjectURL(anchor.href)
  })
}
