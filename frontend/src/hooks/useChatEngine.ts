import { useState, useCallback, useEffect } from "react";
import type { UploadedFile } from "../components/FileUploadPanel";
import type { ChatMessage } from "../components/ChatArea";
import { api, setSessionId } from "../services/api";

interface ChatSession {
  id: string;
  name: string;
  fileName?: string;
  timestamp: Date;
  messages: ChatMessage[];
  file: UploadedFile | null;
}

const generateId = () => Math.random().toString(36).slice(2, 10);

// Local storage key
const STORAGE_KEY = "excel_analytics_sessions";
const ACTIVE_SESSION_KEY = "excel_analytics_active_session";

// Save sessions to localStorage
const saveSessions = (sessions: ChatSession[]) => {
  try {
    const serialized = sessions.map(s => ({
      ...s,
      timestamp: s.timestamp.toISOString()
    }));
    localStorage.setItem(STORAGE_KEY, JSON.stringify(serialized));
  } catch (error) {
    console.error("Failed to save sessions to localStorage:", error);
  }
};

// Load sessions from localStorage
const loadSessions = (): ChatSession[] => {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (!stored) return [];
    
    const parsed = JSON.parse(stored);
    return parsed.map((s: any) => ({
      ...s,
      timestamp: new Date(s.timestamp)
    }));
  } catch (error) {
    console.error("Failed to load sessions from localStorage:", error);
    return [];
  }
};

// Save active session ID
const saveActiveSessionId = (id: string) => {
  try {
    localStorage.setItem(ACTIVE_SESSION_KEY, id);
  } catch (error) {
    console.error("Failed to save active session:", error);
  }
};

// Load active session ID
const loadActiveSessionId = (): string | null => {
  try {
    return localStorage.getItem(ACTIVE_SESSION_KEY);
  } catch (error) {
    console.error("Failed to load active session:", error);
    return null;
  }
};

export const useChatEngine = () => {
  // Initialize from localStorage or create default
  const [sessions, setSessions] = useState<ChatSession[]>(() => {
    const loaded = loadSessions();
    if (loaded.length > 0) return loaded;
    
    return [{
      id: "default",
      name: "Welcome Chat",
      timestamp: new Date(),
      messages: [],
      file: null,
    }];
  });
  
  const [activeSessionId, setActiveSessionId] = useState(() => {
    const loaded = loadActiveSessionId();
    return loaded || "default";
  });
  
  const [isTyping, setIsTyping] = useState(false);

  const activeSession = sessions.find((s) => s.id === activeSessionId) || sessions[0];
  
  // Save sessions to localStorage whenever they change
  useEffect(() => {
    saveSessions(sessions);
  }, [sessions]);
  
  // Save active session whenever it changes and update API session
  useEffect(() => {
    saveActiveSessionId(activeSessionId);
    setSessionId(activeSessionId);
  }, [activeSessionId]);

  const updateSession = useCallback(
    (id: string, updater: (s: ChatSession) => ChatSession) => {
      setSessions((prev) => prev.map((s) => (s.id === id ? updater(s) : s)));
    },
    []
  );

  const createNewChat = useCallback(() => {
    const newId = generateId();
    const newSession: ChatSession = {
      id: newId,
      name: "New Chat",
      timestamp: new Date(),
      messages: [],
      file: null,
    };
    setSessions((prev) => [newSession, ...prev]);
    setActiveSessionId(newId);
  }, []);

  const deleteSession = useCallback(
    (id: string) => {
      setSessions((prev) => {
        const filtered = prev.filter((s) => s.id !== id);
        if (filtered.length === 0) {
          const fallback: ChatSession = {
            id: generateId(),
            name: "New Chat",
            timestamp: new Date(),
            messages: [],
            file: null,
          };
          setActiveSessionId(fallback.id);
          return [fallback];
        }
        if (activeSessionId === id) {
          setActiveSessionId(filtered[0].id);
        }
        return filtered;
      });
    },
    [activeSessionId]
  );

  const setFile = useCallback(
    (file: UploadedFile) => {
      const sysMsg: ChatMessage = {
        id: generateId(),
        role: "ai",
        content: `Great! I've loaded ${file.name} successfully. The file contains ${file.rowCount} rows and ${file.headers.length} columns from ${file.selectedSheet}. I'm ready to help you analyze this data. What would you like to know?`,
        timestamp: new Date(),
      };

      updateSession(activeSessionId, (s) => ({
        ...s,
        messages: [...s.messages, sysMsg],
        file,
        fileName: file.name,
        name: file.name.replace(/\.(xlsx|xls|csv)$/i, ""),
      }));
    },
    [activeSessionId, updateSession]
  );

  const sendMessage = useCallback(
    async (content: string) => {
      const userMsg: ChatMessage = {
        id: generateId(),
        role: "user",
        content,
        timestamp: new Date(),
      };

      updateSession(activeSessionId, (s) => ({
        ...s,
        messages: [...s.messages, userMsg],
      }));

      setIsTyping(true);

      try {
        // Call the real backend API with retry logic built-in
        const response = await api.ask(content);
        
        let aiContent = "";
        
        if (response.success && response.data?.answer) {
          aiContent = response.data.answer;
        } else {
          // Use the error message from backend (already user-friendly)
          aiContent = response.error || "I'm having trouble processing that question. Could you try rephrasing it?";
        }

        const aiMsg: ChatMessage = {
          id: generateId(),
          role: "ai",
          content: aiContent,
          timestamp: new Date(),
        };

        updateSession(activeSessionId, (s) => ({
          ...s,
          messages: [...s.messages, aiMsg],
        }));
      } catch (error) {
        console.error("Message send error:", error);
        const errorMsg: ChatMessage = {
          id: generateId(),
          role: "ai",
          content: "I'm having trouble connecting right now. Please check your internet connection and make sure the server is running.",
          timestamp: new Date(),
        };

        updateSession(activeSessionId, (s) => ({
          ...s,
          messages: [...s.messages, errorMsg],
        }));
      } finally {
        setIsTyping(false);
      }
    },
    [activeSessionId, updateSession]
  );

  return {
    sessions: sessions.map(({ id, name, fileName, timestamp }) => ({ id, name, fileName, timestamp })),
    activeSessionId,
    activeMessages: activeSession.messages,
    currentFile: activeSession.file,
    isTyping,
    createNewChat,
    setActiveSessionId,
    deleteSession,
    setFile,
    sendMessage,
  };
};
