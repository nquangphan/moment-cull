// Dialog structure adapted from the shadcn/ui Radix registry.
// https://github.com/shadcn-ui/ui/blob/c257f688cf4de7ec10cc1be84cad29cd4631182c/apps/v4/registry/bases/radix/ui/dialog.tsx
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import type { ButtonHTMLAttributes, ComponentProps, ReactNode } from 'react';
import {highConfidenceThreshold} from '../stores/strings';

export function Button({className='',...props}:ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button data-slot="button" type="button" className={'button '+className} {...props}/>;
}
function DialogContent({className,children,...props}:ComponentProps<typeof DialogPrimitive.Content>) {
  return <DialogPrimitive.Portal>
    <DialogPrimitive.Overlay data-slot="dialog-overlay" className="modal-backdrop"/>
    <DialogPrimitive.Content data-slot="dialog-content" className={className} {...props}>
      {children}
    </DialogPrimitive.Content>
  </DialogPrimitive.Portal>;
}
export function Modal({title,subtitle,close,wide=false,children}:{title:string;subtitle?:string;close:()=>void;wide?:boolean;children:ReactNode}) {
  const aria=subtitle?{}:{'aria-describedby':undefined};
  return <DialogPrimitive.Root open onOpenChange={open=>!open&&close()}>
    <DialogContent className={wide?'modal modal-wide':'modal'} {...aria}>
      <header data-slot="dialog-header" className="modal-header">
        <div>
          <DialogPrimitive.Title data-slot="dialog-title">{title}</DialogPrimitive.Title>
          {!!subtitle&&<DialogPrimitive.Description data-slot="dialog-description">{subtitle}</DialogPrimitive.Description>}
        </div>
        <DialogPrimitive.Close data-slot="dialog-close" asChild>
          <Button className="icon-button" aria-label="Đóng"><X size={18}/></Button>
        </DialogPrimitive.Close>
      </header>
      {children}
    </DialogContent>
  </DialogPrimitive.Root>;
}

export function ConfidenceBadge({value}:{value:number|null|undefined}) {
  if(value==null||!Number.isFinite(value))return null;
  const high=value>=highConfidenceThreshold;
  return <small className={'confidence-badge '+(high?'high':'low')}>
    {high?'Tin cậy cao':'Tin cậy thấp'} · {Math.round(value*100)}%
  </small>;
}
