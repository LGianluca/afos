import type { AfosRepository } from "./afosRepository";
import {
  agentPlan,
  agents,
  artifacts,
  chats,
  currentUser,
  documents,
  governedPreEligibilityOutcome,
  projects,
} from "@/utils/mockData";

export const mockAfosRepository: AfosRepository = {
  async getCurrentUser() {
    return currentUser;
  },
  async listProjects() {
    return projects;
  },
  async getProject(id) {
    return projects.find((project) => project.id === id);
  },
  async listChats() {
    return chats;
  },
  async getChat(id) {
    return chats.find((chat) => chat.id === id);
  },
  async getShellData() {
    return {
      projects,
      chats,
      context: { agentPlan, agents, documents, artifacts },
    };
  },
  async evaluatePreEligibility() {
    return governedPreEligibilityOutcome;
  },
};
