import { CharacterStatus } from './types';

export function CharacterStatusBadge({
  status,
}: {
  status: CharacterStatus;
}) {
  const active = status === CharacterStatus.active;
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded px-1.5 py-0.5 text-[10px] font-medium ${
        active ? 'bg-success/10 text-success' : 'bg-subtle text-muted'
      }`}
    >
      {active ? '启用' : '已停用'}
    </span>
  );
}
