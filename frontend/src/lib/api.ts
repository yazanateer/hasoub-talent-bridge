import axios from "axios";

export const api = axios.create({
  baseURL: "/api",
  timeout: 10_000,
});

export interface HealthResponse {
  status: string;
}

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>("/health");
  return data;
}
