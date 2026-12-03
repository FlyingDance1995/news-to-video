import type { FC } from 'react';

interface Props {
  errorMessage: string;
}

const ErrorCard: FC<Props> = ({ errorMessage }) => (
  <div className="flex h-96 w-full flex-col items-center justify-center rounded-lg border-2 border-red-300 border-dashed p-12 dark:border-red-700">
    <p className="mt-2 block w-full text-center font-semibold text-red-600 text-sm dark:text-red-400">
      Đã xảy ra lỗi khi tạo bản xem trước.
    </p>
    <p className="mt-2 block w-full text-center font-semibold text-red-600 text-sm dark:text-red-400">
      {errorMessage}
    </p>
  </div>
);

export default ErrorCard;
