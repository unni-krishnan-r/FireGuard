import type { ComponentProps, ReactNode } from 'react'
import { Slot } from '@radix-ui/react-slot'
import * as Dialog from '@radix-ui/react-dialog'
import { cva } from 'class-variance-authority'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { X } from 'lucide-react'

const button = cva('control inline-flex items-center justify-center gap-2 whitespace-nowrap font-medium', {
  variants: { variant: { outline: 'control-outline', primary: 'control-primary', ghost: 'control-ghost' } },
  defaultVariants: { variant: 'outline' },
})

export function Button({ variant, asChild, className, ...props }: ComponentProps<'button'> & { variant?: 'outline' | 'primary' | 'ghost'; asChild?: boolean }) {
  const Comp = asChild ? Slot : 'button'
  return <Comp className={twMerge(clsx(button({ variant }), className))} {...props} />
}

export function Modal({ title, description, children, close }: { title: string; description: string; children: ReactNode; close: () => void }) {
  return <Dialog.Root open onOpenChange={open => { if (!open) close() }}>
    <Dialog.Portal>
      <Dialog.Overlay className="modal-overlay" />
      <Dialog.Content className="modal-content panel">
        <Dialog.Title className="text-xl font-semibold pr-10">{title}</Dialog.Title>
        <Dialog.Description className="muted mt-2 mb-5">{description}</Dialog.Description>
        <Dialog.Close asChild><Button variant="ghost" aria-label="Close dialog" className="absolute right-3 top-3 icon-control"><X size={18} /></Button></Dialog.Close>
        {children}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
