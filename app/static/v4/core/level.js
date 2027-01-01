// Repli hors connexion pour une ancienne copie sans matrice 07.
const fallback = Array.from({ length: 100 }, (_, i) => 3 * i + Math.round(2703 * i * i / 9801));
export const experience = (owned, read) => owned + 2 * read;

export function levelOf(xp, progress) {
  const value = Math.max(0, Math.floor(Number(xp) || 0));
  const thresholds = progress?.niveaux.seuils || fallback;
  const level = thresholds.filter((n) => n <= value).length;
  const last = level === thresholds.length;
  const ascendance = last ? Math.floor((value - thresholds.at(-1)) / 150) : 0;
  const from = thresholds[level - 1] + ascendance * 150;
  const to = last ? from + 150 : thresholds[level];
  return { level, xp: value, from, to, left: to - value, ...(last ? { ascendance } : {}) };
}

export const nextLevel = ({ level, left, ascendance }) => ascendance == null
  ? `Encore ${left} XP avant le niveau ${level + 1}`
  : `Ascendance ${ascendance} · encore ${left} XP avant le rang suivant`;
