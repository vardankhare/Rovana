"use client";

import React, { useState } from "react";
import { Car } from "lucide-react";

interface VehiclePhotoProps {
  src?: string;
  modelName: string;
  category?: string;
  className?: string;
  size?: "sm" | "md" | "lg";
}

export const getCarImageUrl = (modelName: string, customSrc?: string): string => {
  const name = modelName.toLowerCase();
  if (name.includes("ertiga")) return "/cars/ertiga.jpg";
  if (name.includes("dzire")) return "/cars/dzire.jpg";
  if (name.includes("aura")) return "/cars/aura.jpg";
  if (name.includes("i20")) return "/cars/i20.jpg";
  if (name.includes("tigor") || name.includes("ev")) return "/cars/tigor_ev.jpg";
  if (name.includes("wagon")) return "/cars/wagonr.jpg";

  if (customSrc && customSrc.startsWith("/")) {
    if (customSrc.includes("ertiga")) return "/cars/ertiga.jpg";
    if (customSrc.includes("dzire")) return "/cars/dzire.jpg";
    if (customSrc.includes("aura")) return "/cars/aura.jpg";
    if (customSrc.includes("i20")) return "/cars/i20.jpg";
    if (customSrc.includes("tigor")) return "/cars/tigor_ev.jpg";
    if (customSrc.includes("wagon")) return "/cars/wagonr.jpg";
  }

  return "/cars/dzire.jpg";
};

export const VehiclePhoto: React.FC<VehiclePhotoProps> = ({
  src,
  modelName,
  category = "Sedan",
  className = "",
  size = "md",
}) => {
  const [imageError, setImageError] = useState(false);
  const imageUrl = getCarImageUrl(modelName, src);

  const containerDimensions = {
    sm: "w-24 h-16",
    md: "w-32 sm:w-40 h-20 sm:h-24",
    lg: "w-full max-w-lg h-52 sm:h-60 mx-auto",
  }[size];

  if (imageError) {
    return (
      <div
        className={`${containerDimensions} flex items-center justify-center p-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] text-[#14533C] ${className}`}
      >
        <Car className="h-8 w-8 text-[#14533C]" />
      </div>
    );
  }

  return (
    <div
      className={`relative ${containerDimensions} rounded-lg overflow-hidden border border-[#E2E4E0] bg-[#141817] flex items-center justify-center flex-shrink-0 ${className}`}
      title={`${modelName} — ${category}`}
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={imageUrl}
        alt={modelName}
        onError={() => setImageError(true)}
        className="w-full h-full object-cover"
      />
    </div>
  );
};
