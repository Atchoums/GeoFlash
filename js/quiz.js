export const GENERAL_QUIZ_QUESTION_COUNT = 5;

export function selectRandomQuestions(topics, random = Math.random) {
  const questions = topics.flatMap(topic => topic.quiz || []);
  if (questions.length < GENERAL_QUIZ_QUESTION_COUNT) {
    throw new Error(`Le quiz nécessite au moins ${GENERAL_QUIZ_QUESTION_COUNT} questions.`);
  }

  for (let i = questions.length - 1; i > 0; i--) {
    const swapIndex = Math.floor(random() * (i + 1));
    [questions[i], questions[swapIndex]] = [questions[swapIndex], questions[i]];
  }

  return questions.slice(0, GENERAL_QUIZ_QUESTION_COUNT);
}

// Mélange l'ordre d'affichage des réponses d'une question, sans modifier
// la question d'origine. L'index `reponse` est recalculé pour continuer
// à pointer sur la bonne réponse, où qu'elle tombe après le mélange.
export function shuffleQuestionOptions(question, random = Math.random) {
  const options = question.options.map((option, index) => ({
    option,
    isCorrect: index === question.reponse
  }));

  for (let i = options.length - 1; i > 0; i--) {
    const swapIndex = Math.floor(random() * (i + 1));
    [options[i], options[swapIndex]] = [options[swapIndex], options[i]];
  }

  return {
    ...question,
    options: options.map(({ option }) => option),
    reponse: options.findIndex(({ isCorrect }) => isCorrect)
  };
}

export function calculateQuizXP(score, total) {
  return score * 10 + (score === total ? 15 : 0);
}
