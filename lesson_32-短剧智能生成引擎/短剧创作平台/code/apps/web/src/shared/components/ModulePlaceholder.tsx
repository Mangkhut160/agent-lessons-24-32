import { Icon } from '@/shared/components/Icon';
import type { IconName } from '@/shared/components/Icon';

interface ModulePlaceholderProps {
  title: string;
  description: string;
  icon: IconName;
}

export function ModulePlaceholder({
  title,
  description,
  icon,
}: ModulePlaceholderProps) {
  return (
    <div className="h-full overflow-y-auto p-8">
      <div className="flex min-h-[360px] max-w-3xl flex-col justify-center rounded-lg border border-dashed border-line bg-surface px-10 py-12">
        <span className="mb-5 flex h-12 w-12 items-center justify-center rounded-md bg-subtle text-faint">
          <Icon name={icon} className="h-6 w-6" />
        </span>
        <p className="text-xs font-medium text-faint">模块待实现</p>
        <h1 className="mt-2 text-xl font-semibold">{title}</h1>
        <p className="mt-3 max-w-xl text-sm leading-6 text-muted">
          {description}
        </p>
      </div>
    </div>
  );
}
