'use client'
import ProductFrame from '@/components/ProductFrame'
import { PRODUCTS } from '@/lib/products'
import { Rights } from './Rights'

export default function Page() {
  return <ProductFrame product={PRODUCTS[1]}><Rights /></ProductFrame>
}
