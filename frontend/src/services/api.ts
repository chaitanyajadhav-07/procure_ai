import axios from 'axios';

export const api = axios.create({
  baseURL: '/',
  timeout: 30000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('procureai_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('procureai_token');
      localStorage.removeItem('procureai_user');
    }
    return Promise.reject(error);
  },
);
