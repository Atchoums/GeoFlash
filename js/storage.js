import { GRADES, STORAGE_KEYS } from './data.js';

export function getOwnedItems() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEYS.OWNED_ITEMS) || '[]');
  } catch {
    return [];
  }
}

export function getXPSpent() {
  return parseInt(localStorage.getItem(STORAGE_KEYS.XP_SPENT) || '0', 10);
}

export function getAvailableXP() {
  return Math.max(0, getXP() - getXPSpent());
}

export function getCompletedTopics() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEYS.COMPLETED_TOPICS) || '[]');
  } catch {
    return [];
  }
}

export function getXP() {
  return parseInt(localStorage.getItem(STORAGE_KEYS.XP) || '0', 10);
}

export function addXP(amount) {
  const total = getXP() + amount;
  localStorage.setItem(STORAGE_KEYS.XP, String(total));
  if (typeof window.updateXPUI === 'function') window.updateXPUI();
  if (typeof window.syncProgressToCloud === 'function') window.syncProgressToCloud();
  return total;
}

export function getGradeInfo(xp) {
  let currentIdx = 0;
  for (let i = 0; i < GRADES.length; i++) {
    if (xp >= GRADES[i].min) currentIdx = i;
  }
  const current = GRADES[currentIdx];
  const next = GRADES[currentIdx + 1] || null;
  const progress = next
    ? Math.min(100, Math.round(((xp - current.min) / (next.min - current.min)) * 100))
    : 100;
  return { current, next, progress, level: currentIdx + 1 };
}

export function getLastReadTopicId() {
  return localStorage.getItem(STORAGE_KEYS.LAST_READ_TOPIC) || null;
}

export function markTopicCompleted(topicId) {
  const completed = getCompletedTopics();
  const isFirstTime = !completed.includes(topicId);

  if (isFirstTime) {
    completed.push(topicId);
    localStorage.setItem(STORAGE_KEYS.COMPLETED_TOPICS, JSON.stringify(completed));
  }

  // Dernier sujet lu (y compris en relecture) : c'est celui
  // affiché par défaut à l'ouverture de l'application.
  localStorage.setItem(STORAGE_KEYS.LAST_READ_TOPIC, topicId);

  if (typeof window.syncProgressToCloud === 'function') window.syncProgressToCloud();
  return isFirstTime;
}
