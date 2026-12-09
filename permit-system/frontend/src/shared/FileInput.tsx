import { useTranslation } from 'react-i18next'

export default function FileInput({
  id,
  onFile,
  accept,
  disabled,
  testId,
}: {
  id?: string
  onFile: (f: File | null) => void
  accept?: string
  disabled?: boolean
  testId?: string
}) {
  const { t } = useTranslation()
  return (
    <input
      id={id}
      data-testid={testId}
      type="file"
      accept={accept}
      disabled={disabled}
      aria-label={t('common.chooseFile')}
      className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-sm"
      onChange={(e) => onFile(e.target.files?.[0] ?? null)}
    />
  )
}
