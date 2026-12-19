import type {ComponentPropsWithoutRef} from 'react'
export default function Image({priority, ...props}: ComponentPropsWithoutRef<'img'> & {priority?: boolean}) {
    return <img loading={priority ? 'eager' : 'lazy'} {...props} />
}
