import type { FC } from 'react';

const LoadingCard: FC = () => (
  <div className="flex h-96 w-full items-center rounded-lg border-2 border-blue-400 border-dashed p-12 dark:border-blue-500">
    <span className="mt-2 block w-full text-center font-semibold text-blue-600 text-sm dark:text-blue-300">
      Đang tải bản xem trước...
    </span>
  </div>
);

export default LoadingCard;
