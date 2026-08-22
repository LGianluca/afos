"use client";

import Link from "next/link";
import Image from "next/image";

import { APP_CONFIG } from "@/lib/utils/const.utils";
import type { BrandProps } from "@/lib/types/ui.types";

import styles from "./brand.module.scss";

export function Brand({ size = 32, onNavigate }: BrandProps) {
  const brandRowClass = `${styles.brandRow} w-100 f-row a-center px-4 g-5`;
  const brandClass = `${styles.brand} f-column mnw-0`;
  return (
    <Link href="/" className={brandRowClass} onClick={onNavigate}>
      <Image
        className={styles.logoLight}
        src={APP_CONFIG.logo.light}
        alt="AFOS"
        width={size}
        height={size}
      />
      <Image
        className={styles.logoDark}
        src={APP_CONFIG.logo.dark}
        alt=""
        aria-hidden="true"
        width={size}
        height={size}
      />

      <span className={brandClass}>
        {APP_CONFIG.name}
        <small>by {APP_CONFIG.company}</small>
      </span>
    </Link>
  );
}
