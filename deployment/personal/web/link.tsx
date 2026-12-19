import {forwardRef, type ComponentPropsWithoutRef} from 'react'
import {isProductPage, useRouter} from './navigation'

export default forwardRef<HTMLAnchorElement, ComponentPropsWithoutRef<'a'>>(
    function Link({onClick, ...props}, ref) {
        const router = useRouter()
        return <a ref={ref} {...props} onClick={event => {
            onClick?.(event)
            const link = event.currentTarget
            if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
                event.shiftKey || event.altKey || link.hasAttribute('download') ||
                (link.target && link.target !== '_self') || !link.href || !isProductPage(new URL(link.href))) return
            event.preventDefault()
            router.push(link.href)
        }} />
    }
)
