const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

// Session management
let currentSessionId: string | null = null;

export const setSessionId = (sessionId: string) => {
  currentSessionId = sessionId;
};

export const getSessionId = (): string | null => {
  return currentSessionId;
};

const getHeaders = (additionalHeaders: Record<string, string> = {}) => {
  const headers: Record<string, string> = {
    ...additionalHeaders,
  };
  if (currentSessionId) {
    headers["Session-ID"] = currentSessionId;
  }
  return headers;
};

export interface UploadResponse {
  success: boolean;
  data?: {
    table_name: string;
    row_count: number;
    columns: string[];
    text_column?: string;
    file_path?: string;
  };
  error?: string;
  session_id?: string;
}

export interface AskResponse {
  success: boolean;
  data?: {
    answer: string;
    query_type?: string;
    sql_query?: string;
    execution_time?: number;
  };
  error?: string;
}

export interface SchemaResponse {
  success: boolean;
  data?: {
    table_name: string;
    columns: Array<{
      name: string;
      type: string;
      sample_values?: any[];
    }>;
    row_count: number;
  };
  error?: string;
}

export const api = {
  async uploadFile(file: File): Promise<UploadResponse> {
    try {
      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE_URL}/upload`, {
        method: "POST",
        body: formData,
        headers: getHeaders(),
      });

      const result = await response.json();
      
      // Store session ID if provided
      if (result.session_id) {
        setSessionId(result.session_id);
      }
      
      return result;
    } catch (error) {
      console.error("Upload error:", error);
      return {
        success: false,
        error: "Unable to upload file. Please check your connection and try again.",
      };
    }
  },

  async ask(question: string): Promise<AskResponse> {
    try {
      const response = await fetch(`${API_BASE_URL}/ask`, {
        method: "POST",
        headers: getHeaders({
          "Content-Type": "application/json",
        }),
        body: JSON.stringify({ question }),
      });

      return await response.json();
    } catch (error) {
      console.error("Ask error:", error);
      return {
        success: false,
        error: "Unable to process your question. Please check your connection and try again.",
      };
    }
  },

  async getSchema(): Promise<SchemaResponse> {
    try {
      const response = await fetch(`${API_BASE_URL}/schema`, {
        headers: getHeaders(),
      });
      return await response.json();
    } catch (error) {
      console.error("Schema error:", error);
      return {
        success: false,
        error: "Unable to retrieve schema information.",
      };
    }
  },

  async askStream(question: string): Promise<ReadableStream<Uint8Array>> {
    const response = await fetch(`${API_BASE_URL}/ask_stream`, {
      method: "POST",
      headers: getHeaders({
        "Content-Type": "application/json",
      }),
      body: JSON.stringify({ question }),
    });

    if (!response.body) {
      throw new Error("No response body");
    }

    return response.body;
  },
};
