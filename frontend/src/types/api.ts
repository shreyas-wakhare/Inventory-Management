export interface ApiResponse<T> {
  data: T;
  message: string;
}

export interface PaginationMeta {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  meta: PaginationMeta;
}

export interface ValidationErrorDetail {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export interface ApiErrorDetails {
  errors?: ValidationErrorDetail[];
  [key: string]: unknown;
}

export interface ApiErrorPayload {
  error: {
    error_code: string;
    message: string;
    details?: ApiErrorDetails;
    trace_id?: string;
  };
}

export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  database: string;
}
