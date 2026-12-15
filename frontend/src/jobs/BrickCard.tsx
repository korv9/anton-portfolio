/**
 * Re-export of the shared jobBricks <Brick /> primitive from ui/bricks.
 * Kept as BrickCard for backwards compatibility across jobs/ views.
 */
export {
  default,
  type BrickProps as BrickCardProps,
  type BrickTone,
} from '../ui/bricks/Brick'
